#!/usr/bin/env python3
"""电池测试 CSV + 作图配置 -> 循环/工步识别、单位换算、指标计算（纯标准库）。

核心口径：
  * 每个循环的充电/放电容量 = 该循环对应工步的容量累计（默认 cumulative；
    配置可指定 incremental；自动模式按单调性判定）。
  * 比容量 = 绝对容量 / 活性物质量（g）；容量列表头自带单位（mAh/g、Ah/g、Ah/kg、
    mAh、Ah、µAh、mAh/cm²）优先，其次配置里的单位提示，最后才用默认假设（并记录）。
  * 循环编号按配置（1-based / 0-based / 顺序重编 / 偏移）落地。
  * 保持率 = 配置指定的容量类型在目标循环的值 / 基准循环的值 × 100%。
  * 库仑效率 = 配置定义的分子/分母 × 100%（默认 Q_dis/Q_chg）。
  * 缺失值不补造：默认在曲线上留断点；只有配置明确要求 interpolate/hold 才插值/前填，
    并在结果与图中注明。
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
from pathlib import Path

from spec_utils import Spec, flatten, load_json


# --------------------------------------------------------------------------
# 小工具
# --------------------------------------------------------------------------
def _norm(s):
    return str(s).strip().lower()


def parse_number(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            return None
        return float(v)
    s = str(v).strip()
    if not s:
        return None
    if s.lower() in ("-", "--", "na", "n/a", "nan", "null", "none", "inf", "-inf"):
        return None
    # 千分位
    if re.match(r"^[-+]?\d{1,3}(,\d{3})+(\.\d+)?$", s):
        s = s.replace(",", "")
    m = re.match(r"^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", s)
    if not m:
        return None
    try:
        return float(m.group())
    except ValueError:
        return None


def parse_int(v):
    n = parse_number(v)
    if n is None:
        return None
    return int(round(n))


def parse_time_seconds(v):
    n = parse_number(v)
    if n is not None:
        return n
    s = str(v or "").strip()
    if ":" in s:
        parts = s.split(":")
        try:
            parts = [float(p) for p in parts]
        except ValueError:
            return None
        if len(parts) == 3:
            return parts[0] * 3600 + parts[1] * 60 + parts[2]
        if len(parts) == 2:
            return parts[0] * 60 + parts[1]
        if len(parts) == 1:
            return parts[0]
    return None


def _norm_unit(u):
    if u is None:
        return None
    s = str(u).strip().lower()
    s = s.replace("µ", "u").replace("μ", "u").replace("−", "-").replace("–", "-")
    s = s.replace(" ", "")
    mapping = {
        "mah/g": "mAh/g", "mahg-1": "mAh/g", "mah/g-1": "mAh/g", "mag-1": "mAh/g",
        "ah/kg": "mAh/g", "ahkg-1": "mAh/g", "mah·g-1": "mAh/g",
        "ah/g": "Ah/g", "ahg-1": "Ah/g",
        "mah/cm2": "mAh/cm2", "mahcm-2": "mAh/cm2", "mah/cm²": "mAh/cm2", "ah/cm2": "Ah/cm2",
        "mah": "mAh", "ah": "Ah", "uah": "uAh", "µah": "uAh", "c": "C", "coulomb": "C",
        "kv": "kV", "mv": "mV", "v": "V", "volt": "V", "volts": "V",
        "ma": "mA", "a": "A", "amp": "A", "amps": "A", "ua": "uA", "µa": "uA",
        "s": "s", "sec": "s", "second": "s", "seconds": "s", "min": "min", "minute": "min",
        "minutes": "min", "h": "h", "hr": "h", "hour": "h", "hours": "h",
        "g": "g", "mg": "mg", "ug": "ug", "µg": "ug", "kg": "kg",
    }
    return mapping.get(s, str(u).strip())


def detect_capacity_unit(text):
    """从表头/字符串里识别容量单位。返回规范单位或 None。"""
    if not text:
        return None
    s = str(text).lower().replace("µ", "u").replace("μ", "u").replace("−", "-").replace("–", "-")
    s = s.replace(" ", "")
    if "ah/kg" in s or "ahkg-1" in s or "ah·kg-1" in s:
        return "mAh/g"
    if ("ah/g" in s or "ahg-1" in s or "ah·g-1" in s):
        return "Ah/g"
    if ("mah/g" in s or "mahg-1" in s or "mah·g-1" in s or re.search(r"mahg(?:-1)?", s)):
        return "mAh/g"
    if ("/cm2" in s or "/cm²" in s or "cm-2" in s or "cm−2" in s):
        if "uah" in s:
            return "uAh/cm2"
        if "ah/" in s or "ahcm" in s:
            return "Ah/cm2"
        return "mAh/cm2"
    if "uah" in s:
        return "uAh"
    if "mah" in s:
        return "mAh"
    if re.search(r"(?<![a-z])ah(?![a-z])", s) or s in ("ah", "a.h", "a h"):
        return "Ah"
    return None


def detect_voltage_unit(text):
    if not text:
        return None
    s = str(text).lower()
    if re.search(r"(?<![a-z])mv(?![a-z])", s):
        return "mV"
    if re.search(r"(?<![a-z])kv(?![a-z])", s):
        return "kV"
    return None


def detect_current_unit(text):
    if not text:
        return None
    s = str(text).lower()
    if re.search(r"(?<![a-z])ma(?![a-z])", s):
        return "mA"
    if re.search(r"(?<![a-z])ua(?![a-z])", s):
        return "uA"
    if re.search(r"(?<![a-z])a(?![a-z])", s):
        return "A"
    return None


def detect_time_unit(text):
    if not text:
        return None
    s = str(text).lower()
    if re.search(r"(?<![a-z])ms(?![a-z])", s):
        return "ms"
    if re.search(r"(?<![a-z])min(?![a-z])", s):
        return "min"
    if re.search(r"(?<![a-z])h(?![a-z])", s):
        return "h"
    if re.search(r"(?<![a-z])s(?![a-z])", s):
        return "s"
    return None


# --------------------------------------------------------------------------
# 配置归一化
# --------------------------------------------------------------------------
def _container_for(data, names):
    wanted = {re.sub(r"[^a-z0-9]+", "", n.lower()) for n in names}
    found = []

    def walk(obj, prefix):
        if isinstance(obj, dict):
            for k, v in obj.items():
                p = f"{prefix}.{k}" if prefix else str(k)
                kn = re.sub(r"[^a-z0-9]+", "", str(k).lower())
                if kn in wanted and isinstance(v, (dict, list, tuple)):
                    found.append((v, p, k))
                walk(v, p)
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                walk(v, f"{prefix}[{i}]")

    walk(data, "")
    return found[0] if found else (None, None, None)


def parse_length_px(value, key="", unit_hint=None):
    """把图宽解析成像素（SVG 用）。裸数字：<= 30 视为 inch；否则视为 px。"""
    if value is None:
        return None
    unit = None
    if isinstance(value, str):
        m = re.search(r"([a-zA-Z]+|毫米|厘米|英寸|像素)", value)
        if m:
            unit = m.group(1)
        v = parse_number(value)
    else:
        v = parse_number(value)
    if v is None:
        return None
    if unit is None:
        unit = unit_hint
    if unit is None:
        k = re.sub(r"[^a-z]+", "", str(key).lower())
        if "mm" in k or "毫米" in k:
            unit = "mm"
        elif "cm" in k or "厘米" in k:
            unit = "cm"
        elif "in" in k or "inch" in k or "英寸" in k:
            unit = "in"
        elif "px" in k or "pixel" in k or "像素" in k:
            unit = "px"
    if unit:
        u = str(unit).lower()
        if u in ("mm", "毫米"):
            return v / 25.4 * 96.0
        if u in ("cm", "厘米"):
            return v / 2.54 * 96.0
        if u in ("in", "inch", "inches", "英寸"):
            return v * 96.0
        if u in ("px", "pixel", "pixels", "像素"):
            return v
        if u in ("pt",):
            return v / 72.0 * 96.0
    return v * 96.0 if v <= 30 else v


def parse_cycle_range(value):
    """返回 (start, end, explicit_list) 或 None。"""
    if value is None:
        return None
    if isinstance(value, dict):
        start = parse_int(value.get("start") or value.get("from") or value.get("min"))
        end = parse_int(value.get("end") or value.get("to") or value.get("max"))
        if start is not None or end is not None:
            return (start, end, None)
        return None
    if isinstance(value, (list, tuple)):
        nums = [parse_int(x) for x in value]
        nums = [x for x in nums if x is not None]
        if not nums:
            return None
        if len(nums) == 2 and nums[1] - nums[0] >= 2:
            return (min(nums), max(nums), None)
        return (min(nums), max(nums), nums)
    if isinstance(value, (int, float)):
        n = int(value)
        return (None, n, None)
    s = str(value)
    m = re.match(r"^\s*(-?\d+)\s*[-~to]+\s*(-?\d+)\s*$", s, re.I)
    if m:
        return (int(m.group(1)), int(m.group(2)), None)
    nums = [parse_int(x) for x in re.split(r"[,;，；\s]+", s) if parse_int(x) is not None]
    if len(nums) >= 2:
        return (min(nums), max(nums), nums)
    if len(nums) == 1:
        return (None, nums[0], nums)
    return None


def parse_basis(value):
    """容量类型：charge / discharge / None（无法判定）。"""
    if value is None:
        return None
    if isinstance(value, dict):
        parts = " ".join(str(v) for v in value.values())
    else:
        parts = str(value)
    s = parts.lower().replace("−", "-")
    has_dis = any(k in s for k in ("discharge", "放电", "dchg", "dch", "discharg", "q_dis", "qdis", "qd"))
    has_chg = any(k in s for k in ("charge", "充电", "chg", "q_chg", "qchg", "qc"))
    if "discharge" in s or "放电" in s or has_dis:
        return "discharge"
    if "charge" in s or "充电" in s or has_chg:
        return "charge"
    return None


def parse_ce_definition(value):
    """返回 (numerator, denominator)；默认 ('discharge','charge')。"""
    if value is None:
        return "discharge", "charge", "default Q_dis/Q_chg"
    if isinstance(value, dict):
        num = parse_basis(value.get("numerator") or value.get("num") or value.get("top"))
        den = parse_basis(value.get("denominator") or value.get("den") or value.get("bottom"))
        if num and den:
            return num, den, f"config dict {num}/{den}"
    if isinstance(value, bool):
        return "discharge", "charge", "config bool -> default Q_dis/Q_chg"
    s = str(value).strip().lower()
    if not s:
        return "discharge", "charge", "empty -> default Q_dis/Q_chg"
    dis_pat = re.compile(r"discharge|放电|dchg|q_dis|qdis|q_discharge|disch")
    chg_pat = re.compile(r"charge|充电|chg|q_chg|qchg|q_charge")
    dis_m = dis_pat.search(s)
    chg_m = chg_pat.search(s)
    # 注意 "discharge" 里含 "charge"，所以先找 discharge 位置，再找不在 discharge 里的 charge
    if dis_m:
        dis_pos = dis_m.start()
        # 找非 discharge 的 charge
        chg_pos = None
        for m in chg_pat.finditer(s):
            window = s[max(0, m.start() - 3):m.start()]
            if not window.endswith("dis"):
                chg_pos = m.start()
                break
        if chg_pos is not None and chg_pos < dis_pos:
            return "charge", "discharge", f"config text: {s[:80]}"
        return "discharge", "charge", f"config text: {s[:80]}"
    if chg_m:
        # 只有 charge 一个词：常见 "charge/discharge" 被简写成 "charge"？按默认分子放电
        return "discharge", "charge", f"config text (charge only): {s[:80]}"
    return "discharge", "charge", f"unrecognized -> default: {s[:80]}"


def parse_retention_baseline(value):
    if value is None:
        return "first"
    if isinstance(value, dict):
        value = value.get("cycle") or value.get("value") or value.get("baseline") or value.get("reference")
    if isinstance(value, (int, float)):
        return int(value)
    s = str(value).strip()
    sl = s.lower()
    if any(k in sl for k in ("first", "initial", "start", "第一", "首", "初始", "cycle_1", "cycle 1", "c1")):
        return "first"
    if any(k in sl for k in ("max", "highest", "peak", "最大", "最高")):
        return "max"
    if any(k in sl for k in ("last", "final", "end", "最后", "末", "最终")):
        return "last"
    m = re.search(r"-?\d+", sl)
    if m:
        return int(m.group())
    return "first"


def resolve_config(data, path=""):
    s = Spec(data, path)
    cfg = {"config_source": path}

    def take(names, default=None):
        v, p = s.find(names)
        return default if v is None else v

    cfg["case_id"] = take(["case_id", "task_id", "instance_id", "challenge_id", "sample_id"])
    cfg["title"] = take(["title", "figure_title", "plot_title", "chart_title"])

    # ---- 显式列映射 ----
    colmap = {}
    for cname in ["columns", "column_map", "column_mapping", "mapping", "field_map", "fields", "csv_columns",
                  "column_names", "keys"]:
        cont, cp, ck = _container_for(data, [cname])
        if isinstance(cont, dict):
            for k, v in cont.items():
                if isinstance(v, str):
                    colmap[k] = v
            break
    cfg["columns"] = colmap

    # ---- 活性物质量 ----
    raw_mass, mass_path = s.find(["active_mass_mg", "active_mass_g", "active_mass_ug", "active_mass",
                                  "active_material_mass_mg", "active_material_mass_g", "active_material_mass",
                                  "active_material", "electrode_mass", "m_active", "mass_active",
                                  "active_mass_value", "coating_mass", "mass_of_active_material", "mass"])
    if raw_mass is None:
        mcont, mpath, mkey = _container_for(data, ["active_mass", "active_material_mass", "mass",
                                                   "electrode_mass", "m_active", "coating_mass"])
        if isinstance(mcont, dict):
            mv = mcont.get("value", mcont.get("mass", mcont.get("mg")))
            mass_value = parse_number(mv)
            mu = mcont.get("unit") or mcont.get("units")
            if mu:
                mass_unit_str = str(mu)
            raw_mass = mcont
            mass_path = mpath
    mass_unit_hint = take(["active_mass_unit", "mass_unit", "mass_units", "electrode_mass_unit",
                           "active_material_mass_unit", "unit_mass"])
    if mass_unit_hint is None:
        uv, up = s.find(["unit", "units"])
        if uv is not None and _norm_unit(uv) in ("mg", "g", "ug", "kg"):
            mass_unit_hint = uv
    mass_unit_from_key = None
    if mass_path:
        pk = re.sub(r"[^a-z0-9]+", "", mass_path.lower())
        if pk.endswith("mg"):
            mass_unit_from_key = "mg"
        elif pk.endswith("ug"):
            mass_unit_from_key = "ug"
        elif pk.endswith("g"):
            mass_unit_from_key = "g"
    mass_value = None
    mass_unit_str = None
    if isinstance(raw_mass, dict):
        mv = raw_mass.get("value", raw_mass.get("mass", raw_mass.get("mg")))
        mass_value = parse_number(mv)
        mu = raw_mass.get("unit") or raw_mass.get("units")
        if mu:
            mass_unit_str = str(mu)
    elif isinstance(raw_mass, str):
        m = re.search(r"([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)", raw_mass)
        if m:
            mass_value = float(m.group(1))
        mu = re.search(r"(mg|ug|µg|μg|kg|g|毫克|微克|克)\b", raw_mass.lower())
        if mu:
            mass_unit_str = mu.group(1)
    else:
        mass_value = parse_number(raw_mass)
    if mass_value is None:
        mass_value = parse_number(take(["mass_value", "active_mass_value"]))
    mass_unit = _norm_unit(mass_unit_str or mass_unit_hint or mass_unit_from_key)
    mass_unit_assumed = None
    if mass_value is not None and mass_unit is None:
        mass_unit = "mg"
        mass_unit_assumed = "mass unit missing -> assumed mg"
    mass_mg = None
    if mass_value is not None:
        f = {"mg": 1.0, "g": 1000.0, "ug": 1e-3, "kg": 1e6, "毫克": 1.0, "克": 1000.0, "微克": 1e-3}.get(mass_unit, None)
        if f is not None:
            mass_mg = mass_value * f
    cfg["active_mass_value"] = mass_value
    cfg["active_mass_unit"] = mass_unit
    cfg["active_mass_mg"] = mass_mg
    cfg["active_mass_g"] = (mass_mg / 1000.0) if mass_mg is not None else None
    cfg["mass_assumption"] = mass_unit_assumed

    # 面积（面容量用，可选）
    area = parse_number(take(["active_area_cm2", "active_area", "electrode_area_cm2", "electrode_area", "area_cm2", "area"]))
    area_unit = _norm_unit(take(["area_unit", "active_area_unit"]))
    if area is not None and area_unit in ("mm2", "mm^2"):
        area = area / 100.0
    cfg["area_cm2"] = area

    # ---- 目标循环 ----
    target_range = None
    target_raw, target_path = None, None
    for k in ["target_cycle_range", "cycle_range", "plot_cycle_range", "target_cycles_range",
              "target_cycles", "target_cycle"]:
        cont, cp, ck = _container_for(data, [k])
        if cont is not None and (isinstance(cont, (list, tuple, dict))):
            target_range = parse_cycle_range(cont)
            target_raw, target_path = cont, cp
            if target_range is not None:
                break
    if target_range is None:
        for k in ["target_cycle_range", "cycle_range", "plot_cycle_range", "target_cycles_range"]:
            v, p = s.find([k])
            if v is not None:
                target_range = parse_cycle_range(v)
                target_raw, target_path = v, p
                break
    if target_range is None:
        for k in ["target_cycle", "target_cycles", "target_cycle_number", "target_cycle_no",
                  "target_cycle_index", "n_cycles", "num_cycles", "cycle_count", "end_cycle",
                  "cycle_limit", "max_cycle", "target_cycle_end", "cycles", "cycle_end"]:
            v, p = s.find([k])
            if v is not None:
                target_range = parse_cycle_range(v)
                target_raw, target_path = v, p
                break
    cfg["target_cycle_raw"] = target_raw
    cfg["plot_start_cycle"] = None
    if target_range is not None:
        start, end, explicit = target_range
        cfg["target_cycle"] = end
        if start is not None and start != end:
            cfg["plot_start_cycle"] = start
        if explicit:
            cfg["explicit_cycles"] = explicit
        else:
            cfg["explicit_cycles"] = None
    else:
        cfg["target_cycle"] = None
        cfg["explicit_cycles"] = None

    # ---- 保持率基准 / 容量类型 / CE ----
    base_raw, base_path = None, None
    for k in ["retention_baseline", "retention_base", "retention_base_cycle", "retention_baseline_cycle",
              "baseline_cycle", "reference_cycle", "retention_reference", "retention_reference_cycle",
              "capacity_retention_baseline", "base_cycle", "retention_start_cycle"]:
        v, p = s.find([k])
        if v is not None:
            base_raw, base_path = v, p
            break
    if base_raw is None:
        bcont, bpath, bkey = _container_for(data, ["retention_baseline", "retention_base",
                                                    "retention_reference", "baseline", "retention"])
        if isinstance(bcont, dict):
            bv = bcont.get("cycle", bcont.get("value", bcont.get("baseline", bcont.get("reference"))))
            if bv is not None:
                base_raw, base_path = bv, bpath
    cfg["retention_baseline_raw"] = base_raw
    cfg["retention_baseline"] = parse_retention_baseline(base_raw)

    basis_raw, basis_path = None, None
    for k in ["capacity_type", "capacity_basis", "capacity_used", "capacity_kind", "cycling_capacity",
              "capacity_for_retention", "retention_capacity", "retention_capacity_type",
              "capacity_type_for_retention", "capacity_selection", "capacity_column_type"]:
        v, p = s.find([k])
        if v is not None:
            basis_raw, basis_path = v, p
            break
    if basis_raw is None:
        ccont, cpath, ckey = _container_for(data, ["capacity", "cycling_performance", "cycling"])
        if isinstance(ccont, dict):
            for kk in ("type", "basis", "kind", "used", "capacity_type", "capacity_basis"):
                if kk in ccont and isinstance(ccont[kk], str):
                    basis_raw, basis_path = ccont[kk], f"{cpath}.{kk}"
                    break
    cfg["capacity_type_raw"] = basis_raw
    cfg["capacity_basis"] = parse_basis(basis_raw) or "discharge"
    cfg["capacity_basis_explicit"] = parse_basis(basis_raw) is not None

    ce_raw, ce_path = None, None
    for k in ["ce_definition", "coulombic_efficiency_definition", "ce_formula", "ce_calculation",
              "efficiency_definition", "efficiency_formula", "coulombic_efficiency",
              "ce_definition_text", "coulombic_efficiency_formula", "ce_type"]:
        v, p = s.find([k])
        if v is not None:
            ce_raw, ce_path = v, p
            break
    if ce_raw is None:
        econt, epath, ekey = _container_for(data, ["coulombic_efficiency", "ce", "efficiency"])
        if isinstance(econt, dict):
            ce_raw = econt
            ce_path = epath
    num, den, ce_why = parse_ce_definition(ce_raw)
    cfg["ce_definition_raw"] = ce_raw
    cfg["ce_numerator"] = num
    cfg["ce_denominator"] = den
    cfg["ce_reason"] = ce_why

    # ---- 数据单位提示 ----
    data_cap_unit = take(["capacity_unit", "data_capacity_unit", "capacity_column_unit",
                          "source_capacity_unit", "capacity_input_unit", "input_capacity_unit", "csv_capacity_unit"])
    cfg["data_capacity_unit_hint"] = _norm_unit(data_cap_unit) if data_cap_unit else None
    target_cap_unit_raw = take(["target_capacity_unit", "capacity_target_unit", "output_capacity_unit",
                                "plot_capacity_unit", "y_unit", "y_axis_unit", "capacity_display_unit"])
    voltage_unit_hint = _norm_unit(take(["voltage_unit", "data_voltage_unit", "v_unit"]))
    current_unit_hint = _norm_unit(take(["current_unit", "data_current_unit", "i_unit"]))
    time_unit_hint = _norm_unit(take(["time_unit", "data_time_unit", "t_unit"]))
    cfg["voltage_unit_hint"] = voltage_unit_hint
    cfg["current_unit_hint"] = current_unit_hint
    cfg["time_unit_hint"] = time_unit_hint

    # ---- 目标容量口径 ----
    target_kind = None
    if target_cap_unit_raw:
        s_t = str(target_cap_unit_raw).lower()
        if any(k in s_t for k in ("/g", "g-1", "g−1", "specific", "比容量", "gravimetric")):
            target_kind = "specific"
        elif any(k in s_t for k in ("cm2", "cm²", "areal", "面容量")):
            target_kind = "areal"
        elif any(k in s_t for k in ("mah", "ah", "capacity", "容量")):
            target_kind = "absolute"
    if target_kind is None and isinstance(basis_raw, str):
        sl = basis_raw.lower()
        if any(k in sl for k in ("specific", "比容量", "gravimetric")):
            target_kind = "specific"
        elif any(k in sl for k in ("areal", "面容量", "cm2")):
            target_kind = "areal"
    cfg["target_capacity_kind_requested"] = target_kind
    cfg["target_capacity_unit_raw"] = target_cap_unit_raw

    # ---- 容量计数方式 ----
    counting = take(["capacity_counting", "capacity_accounting", "capacity_mode", "capacity_definition",
                     "count_mode", "capacity_count_mode", "capacity_increment_mode"])
    cl = str(counting or "").lower()
    if any(k in cl for k in ("increment", "per_point", "differential", "delta", "逐步", "增量", "逐点",
                             "sum", "求和", "integral", "积分")):
        cfg["capacity_counting"] = "incremental"
    elif any(k in cl for k in ("cumul", "step", "累计", "累积", "总")):
        cfg["capacity_counting"] = "cumulative"
    elif any(k in cl for k in ("auto", "自动")):
        cfg["capacity_counting"] = "auto"
    else:
        cfg["capacity_counting"] = "auto"

    # ---- 缺失策略 ----
    mp = take(["missing_policy", "missing_data", "missing", "handle_missing", "missing_strategy",
               "gap_policy", "interpolation", "missing_handling"])
    mps = str(mp or "").lower()
    if any(k in mps for k in ("interpol", "linear", "插值")):
        cfg["missing_policy"] = "interpolate"
    elif any(k in mps for k in ("drop", "exclude", "skip", "丢弃", "剔除", "跳过")):
        cfg["missing_policy"] = "drop"
    elif any(k in mps for k in ("hold", "forward", "ffill", "前填", "保持")):
        cfg["missing_policy"] = "hold"
    elif any(k in mps for k in ("gap", "none", "break", "leave", "break_line", "间断", "断开", "留空")):
        cfg["missing_policy"] = "gap"
    else:
        cfg["missing_policy"] = "gap"
    cfg["missing_policy_raw"] = mp

    # ---- 充放电曲线选哪些循环 ----
    prof = None
    prof_keys = ["profile_cycles", "show_cycles", "selected_cycles", "charge_discharge_cycles",
                 "curves_cycles", "cycles_to_show", "representative_cycles", "profile_cycle_list",
                 "cycle_profiles", "featured_cycles", "voltage_profile_cycles"]
    for k in prof_keys:
        cont, cp, ck = _container_for(data, [k])
        if cont is not None:
            prof = parse_cycle_range(cont)
            if prof is not None:
                break
    if prof is None:
        for k in prof_keys:
            v, p = s.find([k])
            if v is not None:
                prof = parse_cycle_range(v)
                break
    if prof is None:
        nprof = parse_int(take(["n_profile_cycles", "num_profile_cycles", "profile_count", "n_curves"]))
        cfg["profile_cycles"] = None
        cfg["n_profile_cycles"] = nprof
    else:
        start, end, explicit = prof
        if explicit:
            cfg["profile_cycles"] = explicit
            cfg["n_profile_cycles"] = None
        elif start is None:
            cfg["profile_cycles"] = None
            cfg["n_profile_cycles"] = end
        else:
            cfg["profile_cycles"] = list(range(start, end + 1))
            cfg["n_profile_cycles"] = None

    # ---- 循环编号 ----
    numbering = None
    num_path = None
    for k in ["cycle_numbering", "cycle_numbering_scheme", "cycle_number_base", "cycle_index_base",
              "cycle_base", "numbering", "first_cycle_number", "cycle_start", "first_cycle",
              "cycle_start_number", "cycle_offset", "cycle_number_offset", "renumber_cycles"]:
        v, p = s.find([k])
        if v is not None:
            numbering = v
            num_path = p
            break
    cfg["numbering_raw"] = numbering
    cfg["numbering_source"] = num_path
    base = None
    offset = 0
    sequential = False
    if numbering is not None:
        if isinstance(numbering, (int, float)):
            base = int(numbering)
        else:
            sl = str(numbering).strip().lower()
            if any(k in sl for k in ("sequential", "consecutive", "renumber", "顺序", "重新编号", "从1连续")):
                sequential = True
                base = 1
            elif any(k in sl for k in ("0-based", "zero-based", "from_0", "from 0", "start at 0", "zero", "0-based")):
                base = 0
            elif any(k in sl for k in ("1-based", "one-based", "from_1", "from 1", "start at 1", "one")):
                base = 1
            else:
                m = re.search(r"-?\d+", sl)
                if m:
                    base = int(m.group())
    if "offset" in str(num_path or ""):
        offset = base or 0
        base = None
    cfg["numbering_base"] = base
    cfg["numbering_offset"] = offset
    cfg["numbering_sequential"] = sequential

    # ---- 步/工步映射 ----
    step_map = {}
    for k in ["step_map", "step_mapping", "state_map", "mode_map", "工步映射"]:
        cont, cp, ck = _container_for(data, [k])
        if isinstance(cont, dict):
            for kk, vv in cont.items():
                step_map[str(kk).strip().lower()] = str(vv)
            break
    cfg["step_map"] = step_map
    charge_steps = take(["charge_steps", "charge_step_values", "charge_step_ids", "charge_states"])
    discharge_steps = take(["discharge_steps", "discharge_step_values", "discharge_step_ids", "discharge_states"])
    cfg["charge_steps"] = charge_steps
    cfg["discharge_steps"] = discharge_steps
    sign_raw = take(["current_sign_convention", "current_sign", "current_direction", "positive_current",
                     "positive_current_means", "current_positive"])
    cfg["current_positive"] = "discharge" if parse_basis(sign_raw) == "discharge" else "charge"
    cfg["current_positive_raw"] = sign_raw

    # ---- 图尺寸 ----
    width_raw, height_raw, unit_hint = None, None, None
    cont, cp, ck = _container_for(data, ["figure", "plot", "output", "image", "chart", "figure_size",
                                         "size", "canvas", "graph"])
    if isinstance(cont, dict):
        sub = Spec(cont)
        wv, wp = sub.find(["width", "width_px", "figure_width", "w"])
        hv, hp = sub.find(["height", "height_px", "figure_height", "h"])
        uv, up = sub.find(["unit", "units", "size_unit"])
        width_raw, height_raw, unit_hint = wv, hv, uv
        cfg["width_source"] = f"{cp}.{wp}" if wp else None
        cfg["height_source"] = f"{cp}.{hp}" if hp else None
    if (width_raw is None or height_raw is None) and isinstance(cont, (list, tuple)) and len(cont) >= 2:
        width_raw = width_raw if width_raw is not None else cont[0]
        height_raw = height_raw if height_raw is not None else cont[1]
    if width_raw is None:
        for k in ["figure_width_px", "figure_width_in", "figure_width_mm", "figure_width",
                  "image_width_px", "image_width", "plot_width_px", "plot_width", "output_width",
                  "target_width", "svg_width", "width_px", "width"]:
            v, p = s.find([k])
            if v is not None:
                width_raw, cfg["width_source"] = v, p
                break
    if height_raw is None:
        for k in ["figure_height_px", "figure_height_in", "figure_height_mm", "figure_height",
                  "image_height_px", "image_height", "plot_height_px", "plot_height", "output_height",
                  "target_height", "svg_height", "height_px", "height"]:
            v, p = s.find([k])
            if v is not None:
                height_raw, cfg["height_source"] = v, p
                break
    if unit_hint is None:
        uv, up = s.find(["size_unit", "figure_unit", "dimension_unit", "unit"])
        unit_hint = uv
    cfg["figure_width_px"] = parse_length_px(width_raw, cfg.get("width_source") or "", unit_hint) or 1800.0
    cfg["figure_height_px"] = parse_length_px(height_raw, cfg.get("height_source") or "", unit_hint)
    layout_raw = take(["layout", "orientation", "figure_layout", "panel_layout", "arrangement", "subplot_layout"])
    cfg["layout_raw"] = layout_raw
    if layout_raw is not None and any(k in str(layout_raw).lower() for k in ("vertical", "stack", "column", "1col", "竖")):
        cfg["layout"] = "vertical"
    elif layout_raw is not None and any(k in str(layout_raw).lower() for k in ("horizontal", "row", "2col", "side", "横")):
        cfg["layout"] = "horizontal"
    else:
        cfg["layout"] = None
    cfg["aspect_ratio"] = parse_number(take(["aspect_ratio", "aspect", "height_width_ratio", "height_over_width"]))

    # ---- 标签/样式（可选覆盖） ----
    cfg["xlabel"] = take(["xlabel", "x_label", "x_axis_label"])
    cfg["ylabel"] = take(["ylabel", "y_label", "y_axis_label"])
    cfg["legend"] = take(["legend", "show_legend"])
    cfg["colors"] = take(["colors", "palette", "color_scheme"])

    # ---- 未识别键 ----
    unmapped = []
    for p, _v in s.flat:
        leaf = re.sub(r"[^a-z0-9]+", "", p.split(".")[-1].lower())
        if not leaf or p in s.used:
            continue
        if leaf in ("description", "notes", "note", "comment", "comments", "schema", "version",
                    "instruction", "instructions", "config", "requirements", "name"):
            continue
        unmapped.append(p)
    cfg["unmapped_keys"] = sorted(set(unmapped))
    return cfg


# --------------------------------------------------------------------------
# CSV 读取与列识别
# --------------------------------------------------------------------------
def read_csv_text(path):
    raw = Path(path).read_bytes()
    text = None
    used_enc = None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            text = raw.decode(enc)
            used_enc = enc
            break
        except Exception:
            continue
    if text is None:
        raise ValueError("cannot decode CSV")
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if not lines:
        raise ValueError("empty CSV")
    sample = "\n".join(lines[:20])
    delim = ","
    best = 0
    for cand in (",", ";", "\t", "|"):
        c = sample.count(cand)
        if c > best:
            best, delim = c, cand
    rows = list(csv.reader(io.StringIO("\n".join(lines)), delimiter=delim))
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    if not rows:
        raise ValueError("no rows in CSV")
    header = [str(c).strip().lstrip("\ufeff") for c in rows[0]]
    data = rows[1:]
    return {"header": header, "rows": data, "encoding": used_enc, "delimiter": delim}


def _capacity_like(hl):
    if any(k in hl for k in ("efficiency", "库仑效率", "retention", "保持率", "energy density", "能量密度",
                             "specific energy", "比能量", "watt", "power")):
        return False
    if any(k in hl for k in ("capacity", "容量")):
        return True
    if re.search(r"(?<![a-z])cap(?![a-z])", hl):
        return True
    if re.search(r"(?<![a-z])q[_\-]?(dis|chg|dchg|discharge|charge|d|q)(?![a-z])", hl):
        return True
    if hl in ("cap", "q", "q_mah", "q_mah_g", "charge_cap", "discharge_cap", "chg_cap", "dis_cap"):
        return True
    if re.match(r"^(q|cap)[_\-]?(chg|dis|charge|discharge|dchg)?[_\-]?(mah|ah|g)?$", hl):
        return True
    return False


def classify_header(h):
    hl = re.sub(r"\s+", " ", str(h).strip().lower())
    if not hl:
        return None
    if any(k in hl for k in ("efficiency", "库仑效率", "retention", "保持率")):
        return ("ignore", None)
    if _capacity_like(hl):
        # 工步列可能叫 charge_discharge capacity? 不太可能；容量列优先
        return ("capacity", {"header": h, "raw": hl})
    if any(k in hl for k in ("cycle", "循环", "圈")) or re.match(r"^(n|no\.?|index|idx)$", hl) \
            or re.search(r"(?<![a-z])cyc(?![a-z])", hl):
        return ("cycle", None)
    if any(k in hl for k in ("voltage", "电压", "potential", "电位")) or hl in ("v", "volt", "volts", "e"):
        return ("voltage", None)
    if any(k in hl for k in ("current", "电流")) or hl in ("i", "amp", "amps", "a"):
        return ("current", None)
    if any(k in hl for k in ("time", "时间")) or hl in ("t", "sec", "secs", "second", "seconds") or "timestamp" in hl:
        return ("time", None)
    if any(k in hl for k in ("step", "工步", "charge_discharge", "charge/discharge", "step_type", "step_type",
                             "mode", "state", "状态", "过程", "process", "type", "protocol")) and not _capacity_like(hl):
        return ("step", None)
    return None


def detect_columns(header, cfg):
    roles = {"cycle": None, "step": None, "voltage": None, "current": None, "time": None}
    cap_cols = []
    for h in header:
        res = classify_header(h)
        if not res:
            continue
        role, meta = res
        if role == "capacity":
            hl = meta["raw"]
            dis = any(k in hl for k in ("discharge", "放电", "dchg", "q_dis", "qdis", "dis_cap", "discharge_")) or hl.startswith("dis")
            chg = (any(k in hl for k in ("charge", "充电", "chg", "q_chg", "qchg", "chg_cap")) or hl.startswith("chg")) and not dis
            specific = any(k in hl for k in ("specific", "比容量", "gravimetric"))
            unit = detect_capacity_unit(hl)
            if specific and unit is None:
                unit = "mAh/g"
            if unit is None and cfg.get("data_capacity_unit_hint"):
                unit = cfg["data_capacity_unit_hint"]
            if unit is None:
                unit = "mAh/g" if specific else "mAh"
            phase = "discharge" if dis else ("charge" if chg else "unknown")
            cap_cols.append({"header": h, "phase": phase, "specific": specific or unit.endswith("/g"),
                             "unit": unit})
        elif role in roles and roles[role] is None:
            # 优先名称更明确的列：cycle 优先含 cycle/循环 的
            roles[role] = h

    # 显式列映射覆盖
    cm = cfg.get("columns") or {}
    if cm:
        norm = {re.sub(r"[^a-z0-9]+", "", str(k).lower()): str(v) for k, v in cm.items()}
        hset = {h: h for h in header}

        def pick(*keys):
            for k in keys:
                for nk, actual in norm.items():
                    if k in nk and actual in hset:
                        return actual
            return None
        for role in ("cycle", "step", "voltage", "current", "time"):
            v = pick(role) or (pick({"voltage": "volt", "current": "curr", "cycle": "cycl", "time": "time"}.get(role, role)))
            if v:
                roles[role] = v
        explicit_cap = {}
        for k, actual in norm.items():
            if actual not in hset or not _capacity_like(actual.lower()):
                continue
            if "charge" in k or "chg" in k:
                explicit_cap.setdefault("charge", actual)
            elif "discharge" in k or "dis" in k:
                explicit_cap.setdefault("discharge", actual)
            else:
                explicit_cap.setdefault("capacity", actual)
        # 用显式映射更新/追加容量列
        existing = {c["header"]: c for c in cap_cols}
        for phase, actual in explicit_cap.items():
            if actual in existing:
                c = existing[actual]
                if phase in ("charge", "discharge"):
                    c["phase"] = phase
            else:
                unit = detect_capacity_unit(actual.lower()) or cfg.get("data_capacity_unit_hint") or "mAh"
                cap_cols.append({"header": actual, "phase": phase if phase in ("charge", "discharge") else "unknown",
                                 "specific": unit.endswith("/g"), "unit": unit})
        cfg["explicit_capacity_phase"] = explicit_cap or None
    return roles, cap_cols


def choose_capacity_strategy(cap_cols, header, roles, cfg, target_kind):
    """返回 (strategy, info)。strategy in {'phase_columns','generic_step','generic_inferred','summary'}."""
    if not cap_cols:
        return None, None
    # 选择目标口径对应的列优先
    def score_col(c, kind):
        s = 0
        if kind == "specific":
            s += 2 if c["unit"].endswith("/g") else 0
        elif kind == "areal":
            s += 2 if "/cm2" in c["unit"] else 0
        else:
            s += 2 if c["unit"] in ("mAh", "Ah", "uAh", "C") else 0
        return s
    charge_cols = [c for c in cap_cols if c["phase"] == "charge"]
    discharge_cols = [c for c in cap_cols if c["phase"] == "discharge"]
    generic_cols = [c for c in cap_cols if c["phase"] == "unknown"]
    charge = max(charge_cols, key=lambda c: score_col(c, target_kind)) if charge_cols else None
    discharge = max(discharge_cols, key=lambda c: score_col(c, target_kind)) if discharge_cols else None
    generic = max(generic_cols, key=lambda c: score_col(c, target_kind)) if generic_cols else None

    if charge and discharge:
        # 每循环汇总型列（有 step 时也可按工步取值）
        strategy = "summary" if not roles.get("step") else "phase_columns"
        return strategy, {"charge": charge, "discharge": discharge, "generic": generic}
    if generic and roles.get("step"):
        return "generic_step", {"generic": generic, "charge": charge, "discharge": discharge}
    if generic:
        return "generic_inferred", {"generic": generic, "charge": charge, "discharge": discharge}
    if (charge or discharge) and roles.get("step"):
        return "phase_columns", {"charge": charge, "discharge": discharge, "generic": generic}
    if charge or discharge:
        return "phase_columns", {"charge": charge, "discharge": discharge, "generic": generic}
    return None, None


# --------------------------------------------------------------------------
# 工步分类
# --------------------------------------------------------------------------
def classify_step(value, cfg):
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    low = raw.lower()
    # 配置显式映射
    sm = cfg.get("step_map") or {}
    if low in sm:
        b = parse_basis(sm[low])
        if b:
            return b
    for key in ("charge_steps", "discharge_steps"):
        vals = cfg.get(key)
        if vals is not None:
            if isinstance(vals, (list, tuple)):
                items = [str(x).strip().lower() for x in vals]
            else:
                items = [x.strip().lower() for x in re.split(r"[,;，；\s]+", str(vals)) if x.strip()]
            if low in items or raw in items:
                return "charge" if key == "charge_steps" else "discharge"
    # 关键词（先判放电，因为 discharge 含 charge）
    dis_keys = ("discharge", "dchg", "d_chg", "dis_", "dis-", "放电", "放", "dch", "disch", "qdis", "q_dis")
    chg_keys = ("charge", "chg", "ch_", "ch-", "充电", "充", "qchg", "q_chg")
    if any(k in low for k in dis_keys):
        return "discharge"
    if any(k in low for k in chg_keys):
        return "charge"
    # 常见数字工步编码（Neware: 1 CC_Chg, 2 CC_DChg, 3 CV_Chg, 4 CV_DChg）
    if re.match(r"^-?\d+(\.0+)?$", low):
        n = int(float(low))
        if n in (1, 3):
            return "charge"
        if n in (2, 4):
            return "discharge"
        return None
    if low in ("c", "ch", "c1"):
        return "charge"
    if low in ("d", "dis", "d1"):
        return "discharge"
    if any(k in low for k in ("rest", "静置", "ocv", "open circuit", "pause", "搁置")):
        return None
    return None


# --------------------------------------------------------------------------
# 载入为逐行记录
# --------------------------------------------------------------------------
def normalize_rows(table, roles, cap_cols, cfg, strategy, colinfo):
    header = table["header"]
    hidx = {h: i for i, h in enumerate(header)}
    rows = []
    raw_rows = table["rows"]
    # 单位行检测（第一数据行）
    unit_row = None
    if raw_rows:
        first = raw_rows[0]
        for role, meta, name in (("voltage", None, roles.get("voltage")),
                                 ("current", None, roles.get("current")),
                                 ("time", None, roles.get("time"))):
            if name and hidx.get(name) is not None:
                cell = first[hidx[name]] if hidx[name] < len(first) else ""
                if cell and parse_number(cell) is None and re.search(r"[A-Za-zµμ/]", str(cell)):
                    unit_row = first
                    break
    # 若第一行像单位行（cycle 不是数字而像单位/表头），跳过
    if unit_row is None and raw_rows:
        first = raw_rows[0]
        if roles.get("cycle") and hidx.get(roles["cycle"]) is not None:
            cell = first[hidx[roles["cycle"]]] if hidx[roles["cycle"]] < len(first) else ""
            if cell and parse_number(cell) is None and any(k in str(cell).lower() for k in ("cycle", "循环")):
                unit_row = first
        if unit_row is None:
            # 检查所有容量列均为非数字且含单位
            all_units = True
            saw = False
            for c in cap_cols:
                idx = hidx.get(c["header"])
                if idx is None:
                    continue
                cell = first[idx] if idx < len(first) else ""
                if cell and parse_number(cell) is None and re.search(r"[A-Za-zµμ/]", str(cell)):
                    saw = True
                elif cell:
                    all_units = False
            if saw and all_units:
                unit_row = first
    if unit_row is not None:
        # 用单位行更新单位提示
        for c in cap_cols:
            idx = hidx.get(c["header"])
            if idx is not None and idx < len(unit_row):
                u = detect_capacity_unit(str(unit_row[idx]))
                if u:
                    c["unit"] = u
                    c["specific"] = u.endswith("/g")
        raw_rows = raw_rows[1:]

    # 单位提示（配置）
    v_unit_hint = cfg.get("voltage_unit_hint")
    i_unit_hint = cfg.get("current_unit_hint")
    t_unit_hint = cfg.get("time_unit_hint")

    for ridx, cells in enumerate(raw_rows):
        if not any(str(c).strip() for c in cells):
            continue
        rec = {"_i": ridx, "_raw": cells}
        for role in ("cycle", "step", "voltage", "current", "time"):
            hname = roles.get(role)
            if hname and hidx.get(hname) is not None and hidx[hname] < len(cells):
                rec[role] = cells[hidx[hname]]
            else:
                rec[role] = None
        # 各容量列的值
        rec["_cap"] = {}
        for c in cap_cols:
            hname = c["header"]
            idx = hidx.get(hname)
            rec["_cap"][hname] = parse_number(cells[idx]) if idx is not None and idx < len(cells) else None
        rows.append(rec)
    return rows, unit_row is not None


def _unit_to_mah(unit, value):
    """绝对容量 -> mAh。"""
    if value is None:
        return None
    u = _norm_unit(unit)
    if u == "mAh":
        return value
    if u == "Ah":
        return value * 1000.0
    if u == "uAh":
        return value / 1000.0
    if u == "C":
        return value / 3.6
    return None


def _unit_to_specific(unit, value):
    """比容量 -> mAh/g（不依赖质量）。"""
    if value is None:
        return None
    u = _norm_unit(unit)
    if u == "mAh/g":
        return value
    if u == "Ah/g":
        return value * 1000.0
    return None


def _unit_factor_to_mAh_per_target(unit, target_kind, mass_g, area_cm2):
    """数据单位 -> 目标口径的线性因子；不可换算返回 None。"""
    u = _norm_unit(unit)
    if target_kind == "specific":
        if u == "mAh/g":
            return 1.0
        if u == "Ah/g":
            return 1000.0
        if u in ("mAh", "Ah", "uAh", "C") and mass_g:
            base = {"mAh": 1.0, "Ah": 1000.0, "uAh": 1e-3, "C": 1 / 3.6}[u]
            return base / mass_g
        if u == "mAh/cm2" and area_cm2 and mass_g:
            return area_cm2 / mass_g
        if u == "Ah/cm2" and area_cm2 and mass_g:
            return 1000.0 * area_cm2 / mass_g
        return None
    if target_kind == "absolute":
        if u == "mAh":
            return 1.0
        if u == "Ah":
            return 1000.0
        if u == "uAh":
            return 1e-3
        if u == "C":
            return 1 / 3.6
        if u == "mAh/g":
            return mass_g
        if u == "Ah/g":
            return 1000.0 * mass_g
        if u == "mAh/cm2":
            return area_cm2
        if u == "Ah/cm2":
            return 1000.0 * area_cm2
        return None
    if target_kind == "areal":
        if u == "mAh/cm2":
            return 1.0
        if u == "Ah/cm2":
            return 1000.0
        if u in ("mAh", "Ah", "uAh", "C") and area_cm2:
            base = _unit_to_mah(u, 1.0)
            return base / area_cm2
        if u == "mAh/g" and area_cm2 and mass_g:
            return mass_g / area_cm2
        if u == "Ah/g" and area_cm2 and mass_g:
            return 1000.0 * mass_g / area_cm2
        return None
    return None


def phase_capacity(values, mode="auto"):
    """计算一个工步的容量总量与逐点累计 x（与 values 等长，None 处为 None）。

    返回 (total, xs, detected_mode, reset_count)。
    """
    idxs = [i for i, v in enumerate(values) if v is not None]
    if not idxs:
        return None, [None] * len(values), None, 0
    vals = [values[i] for i in idxs]
    n = len(vals)
    scale = max(abs(v) for v in vals) or 1.0
    rng = max(vals) - min(vals)
    if mode == "incremental":
        total = 0.0
        xs = [None] * len(values)
        for i in idxs:
            v = values[i]
            xs[i] = total
            total += abs(v)
        return total, xs, "incremental", 0
    if n == 1 or rng <= 1e-9 * scale:
        total = abs(vals[-1])
        xs = [None] * len(values)
        xs[idxs[-1]] = 0.0
        # 单点/常量：profile x 无法给出；total 视为该工步容量
        return total, xs, "constant", 0
    diffs = [vals[i + 1] - vals[i] for i in range(n - 1)]
    neg_frac = sum(1 for d in diffs if d < -1e-9 * scale) / max(1, len(diffs))
    if mode == "auto":
        mode = "incremental" if neg_frac > 0.35 else "cumulative"
    # cumulative：按负跳变切成段，每段取 max-min（单点段取绝对值）
    thresh = max(1e-9, 0.02 * rng)
    segs = []
    cur = [vals[0]]
    cur_idx = [idxs[0]]
    for k in range(1, n):
        if vals[k] - cur[-1] < -thresh:
            segs.append((cur_idx, cur))
            cur = [vals[k]]
            cur_idx = [idxs[k]]
        else:
            cur.append(vals[k])
            cur_idx.append(idxs[k])
    segs.append((cur_idx, cur))
    total = 0.0
    xs = [None] * len(values)
    resets = max(0, len(segs) - 1)
    for s_idx, s_vals in segs:
        if len(s_vals) == 1:
            seg_total = abs(s_vals[0])
            xs[s_idx[0]] = total
        else:
            smin = min(s_vals)
            seg_total = max(s_vals) - smin
            for j, i in enumerate(s_idx):
                xs[i] = total + (s_vals[j] - smin)
        total += seg_total
    return total, xs, "cumulative", resets


# --------------------------------------------------------------------------
# 主计算
# --------------------------------------------------------------------------
def _mean(xs):
    vs = [x for x in xs if x is not None]
    return sum(vs) / len(vs) if vs else None


def compute(table, cfg):
    header = table["header"]
    rows_raw = table["rows"]
    warnings = []
    roles, cap_cols = detect_columns(header, cfg)

    # 目标容量口径（需要数据单位判断）
    mass_g = cfg.get("active_mass_g")
    area_cm2 = cfg.get("area_cm2")

    # 决定使用哪些容量列
    # 先做一次单位/策略选择（用请求的目标口径）
    target_kind_req = cfg.get("target_capacity_kind_requested")
    strategy, colinfo = choose_capacity_strategy(cap_cols, header, roles, cfg, target_kind_req or "specific")
    if strategy is None:
        raise ValueError("no capacity column recognized in CSV header: %r" % (header,))

    rows, skipped_unit_row = normalize_rows(table, roles, cap_cols, cfg, strategy, colinfo or {})
    if not rows:
        raise ValueError("CSV has no data rows")

    # ---- 循环/工步/相别解析 ----
    cycle_raws = []
    prev_cycle = None
    prev_step = None
    prev_cycle_for_step = None
    for rec in rows:
        c = parse_int(rec.get("cycle"))
        if c is None:
            c = prev_cycle
        cycle_raws.append(c)
        prev_cycle = c
    # 仍无 cycle：推断
    have_cycles = any(c is not None for c in cycle_raws)
    if not have_cycles:
        inferred = []
        cur_cycle = 1
        last_phase = None
        for rec in rows:
            phase = classify_step(rec.get("step"), cfg) if roles.get("step") else None
            if phase is None and roles.get("current"):
                i = parse_number(rec.get("current"))
                if i is not None:
                    if cfg.get("current_positive") == "discharge":
                        phase = "discharge" if i > 0 else ("charge" if i < 0 else None)
                    else:
                        phase = "charge" if i > 0 else ("discharge" if i < 0 else None)
            if phase and last_phase == "discharge" and phase == "charge":
                cur_cycle += 1
            if phase:
                last_phase = phase
            inferred.append(cur_cycle)
        cycle_raws = inferred
        warnings.append("no cycle column: cycles inferred from charge/discharge step transitions")
        have_cycles = True

    # 若时间列整体递减（倒序导出），先翻转顺序，避免容量累计方向误判
    if roles.get("time"):
        ts = [parse_time_seconds(r.get("time")) for r in rows]
        if len(ts) > 2 and all(t is not None for t in ts):
            negs = sum(1 for a, b in zip(ts, ts[1:]) if b < a - 1e-9)
            if negs > 0.7 * (len(ts) - 1):
                rows.reverse()
                cycle_raws.reverse()
                warnings.append("time column decreases: reversed row order before step segmentation")

    # 编号映射
    base = cfg.get("numbering_base")
    offset = int(cfg.get("numbering_offset") or 0)
    sequential = bool(cfg.get("numbering_sequential"))
    uniq = sorted({c for c in cycle_raws if c is not None})
    cmap = {}
    if sequential:
        for i, c in enumerate(uniq):
            cmap[c] = (base if base is not None else 1) + i
    elif base is not None and uniq:
        shift = base - uniq[0]
        for c in uniq:
            cmap[c] = c + shift
    elif offset:
        for c in uniq:
            cmap[c] = c + offset
    else:
        for c in uniq:
            cmap[c] = c
    cycles_all = [cmap.get(c, c) for c in cycle_raws]

    # ---- 选中容量列 ----
    info = colinfo or {}
    generic_col = info.get("generic")
    charge_col = info.get("charge")
    discharge_col = info.get("discharge")

    # 列的单位（用于换算）
    def col_unit(c):
        return c["unit"] if c else None

    # 数据单位决定目标口径
    units_used = []
    if generic_col:
        units_used.append(generic_col["unit"])
    if charge_col:
        units_used.append(charge_col["unit"])
    if discharge_col:
        units_used.append(discharge_col["unit"])
    # 统一口径推断：优先 generic，其次 charge/discharge
    primary_unit = units_used[0] if units_used else "mAh"
    target_kind = target_kind_req
    assumptions = []
    if target_kind is None:
        if primary_unit.endswith("/g") or primary_unit in ("Ah/kg",):
            target_kind = "specific"
        elif "/cm2" in primary_unit:
            target_kind = "areal"
        elif mass_g:
            target_kind = "specific"
        elif area_cm2 and any("/cm2" in u for u in units_used):
            target_kind = "areal"
        else:
            target_kind = "absolute"
    # 是否可换算
    def convert_factor(unit):
        return _unit_factor_to_mAh_per_target(unit, target_kind, mass_g, area_cm2)

    if target_kind == "specific" and mass_g is None:
        # 无质量且数据非比容量 -> 退化
        if not primary_unit.endswith("/g"):
            target_kind = "absolute"
            warnings.append("specific capacity requested but active mass is missing; using absolute capacity instead")
    if target_kind == "absolute" and not any(convert_factor(u) is not None for u in units_used):
        target_kind = "specific" if primary_unit.endswith("/g") else "absolute"
        warnings.append("target absolute capacity not convertible from data unit; using data unit")
    if target_kind == "areal" and area_cm2 is None:
        if primary_unit.endswith("/g") or mass_g:
            target_kind = "specific"
        else:
            target_kind = "absolute"
        warnings.append("areal capacity requested but area is missing; falling back to %s" % target_kind)
    # 若所选列的单位无法换算到目标口径，尝试改用其他口径同列（数据单位）
    if convert_factor(primary_unit) is None:
        # 如果所选列无法转换，尝试直接以数据单位为目标
        if primary_unit.endswith("/g"):
            target_kind = "specific"
        elif "/cm2" in primary_unit:
            target_kind = "areal"
        else:
            target_kind = "absolute"
        if convert_factor(primary_unit) is None:
            warnings.append(f"unit conversion {primary_unit} -> {target_kind} unavailable; using raw values")
    unit_label = {"specific": "mAh/g", "absolute": "mAh", "areal": "mAh/cm2"}[target_kind]
    cfg["target_capacity_kind"] = target_kind
    cfg["capacity_unit_label"] = unit_label

    # 每个容量列换算因子（按列自己的单位）
    def col_factor(c):
        if c is None:
            return None
        f = convert_factor(c["unit"])
        if f is None:
            # 若直接用目标口径相同单位则 1
            u = c["unit"]
            if (target_kind == "specific" and u in ("mAh/g",)) or \
               (target_kind == "absolute" and u in ("mAh",)) or \
               (target_kind == "areal" and u in ("mAh/cm2",)):
                return 1.0
        return f

    # ---- 逐行确定 phase ----
    phase_of_row = []
    step_counts = {}
    for i, rec in enumerate(rows):
        phase = None
        if roles.get("step"):
            raw_step = rec.get("step")
            if raw_step is None and i > 0 and cycles_all[i] == cycles_all[i - 1]:
                raw_step = rows[i - 1].get("step")
            phase = classify_step(raw_step, cfg)
        if phase is None:
            # 每循环 charge/discharge 列：根据该行哪些列有值
            if charge_col or discharge_col:
                cv = rec["_cap"].get(charge_col["header"]) if charge_col else None
                dv = rec["_cap"].get(discharge_col["header"]) if discharge_col else None
                if cv is not None and dv is None:
                    phase = "charge"
                elif dv is not None and cv is None:
                    phase = "discharge"
                elif cv is not None and dv is not None:
                    phase = "both"
        if phase is None and roles.get("current"):
            cur = parse_number(rec.get("current"))
            if cur is not None and cur != 0:
                if cfg.get("current_positive") == "discharge":
                    phase = "discharge" if cur > 0 else "charge"
                else:
                    phase = "charge" if cur > 0 else "discharge"
        phase_of_row.append(phase)
        if phase:
            step_counts[phase] = step_counts.get(phase, 0) + 1

    # 电压趋势推断（仍无 phase 时）
    if not any(p in ("charge", "discharge") for p in phase_of_row) and roles.get("voltage"):
        vals = [parse_number(r.get("voltage")) for r in rows]
        smooth = []
        for i, v in enumerate(vals):
            window = [x for x in vals[max(0, i - 2):i + 3] if x is not None]
            smooth.append(sum(window) / len(window) if window else None)
        prev = None
        for i, v in enumerate(smooth):
            if v is None:
                phase_of_row[i] = None
                continue
            if prev is None:
                phase_of_row[i] = "charge"
            else:
                d = v - prev
                if d > 1e-6:
                    phase_of_row[i] = "charge"
                elif d < -1e-6:
                    phase_of_row[i] = "discharge"
                else:
                    phase_of_row[i] = phase_of_row[i - 1] if i > 0 else "charge"
            prev = v
        warnings.append("no step/current column: phases inferred from voltage trend")
    # 无 cycle 列的补充：按 phase 变化推断（已处理）
    # 如果 step 存在但部分行为 None（rest 等），保留 None（不参与容量）

    # ---- 逐循环/逐相容量 ----
    # 分组
    by_cycle = {}
    for i, c in enumerate(cycles_all):
        by_cycle.setdefault(c, []).append(i)

    target_cycle = cfg.get("target_cycle")
    if target_cycle is None:
        target_cycle = max(by_cycle) if by_cycle else None
    plot_start = cfg.get("plot_start_cycle")
    if cfg.get("explicit_cycles"):
        sel = sorted(set(cfg["explicit_cycles"]))
        target_cycle = max(sel) if sel else target_cycle
        plot_start = min(sel) if sel else plot_start
    # 计算范围：<= target（>= 1 或 plot_start? 先保留所有 <= target）
    cycles_computed = sorted(c for c in by_cycle if target_cycle is None or c <= target_cycle)
    if not cycles_computed:
        cycles_computed = sorted(by_cycle)
        warnings.append("target cycle below all available cycles; using all available cycles")

    cycle_records = []
    missing = {"incomplete_cycles": [], "missing_charge": [], "missing_discharge": [],
               "policy": cfg["missing_policy"], "interpolated_cycles": [], "dropped_cycles": [],
               "held_cycles": []}
    profile_records = []
    counting_mode_cfg = cfg.get("capacity_counting") or "auto"

    def phase_values(idxs, phase, col):
        """返回 (values list aligned with idxs, xs list, detected_mode, resets)。"""
        if col is None:
            return [None] * len(idxs), [None] * len(idxs), None, 0
        vals = []
        for i in idxs:
            rec = rows[i]
            if phase in ("charge", "discharge") and col["phase"] not in (phase, "unknown"):
                # 列属于另一相，不要误用
                vals.append(None)
                continue
            vals.append(rec["_cap"].get(col["header"]))
        total, xs, mode, resets = phase_capacity(vals, counting_mode_cfg)
        return vals, xs, total, mode, resets

    for cyc in cycles_computed:
        idxs = by_cycle[cyc]
        rec_cyc = {"cycle": cyc, "n_rows": len(idxs)}
        # 各相可用行
        chg_idxs = [i for i in idxs if phase_of_row[i] == "charge"]
        dis_idxs = [i for i in idxs if phase_of_row[i] == "discharge"]
        both_idxs = [i for i in idxs if phase_of_row[i] == "both"]
        any_phase = bool(chg_idxs or dis_idxs or both_idxs)

        # 选择该相容量列
        def pick_col(phase):
            if strategy == "generic_step" and generic_col:
                return generic_col
            if phase == "charge":
                return charge_col or generic_col
            if phase == "discharge":
                return discharge_col or generic_col
            return generic_col

        def compute_phase(phase, p_idxs):
            col = pick_col(phase)
            if col is None:
                return None, None, None
            # 该相行中该列有值的点
            vals = []
            for i in p_idxs:
                vals.append(rows[i]["_cap"].get(col["header"]))
            # 如果该相列在行中缺失（例如用另一列），尝试 generic
            if all(v is None for v in vals) and generic_col is not None and col is not generic_col:
                col = generic_col
                vals = [rows[i]["_cap"].get(col["header"]) for i in p_idxs]
            total_raw, xs, mode, resets = phase_capacity(vals, counting_mode_cfg)
            if total_raw is None:
                return None, None, None
            f = col_factor(col)
            if f is None:
                f = 1.0
            total = total_raw * f
            xvals = [(x * f if x is not None else None) for x in xs]
            return total, xvals, {"unit": col["unit"], "mode": mode, "resets": resets, "col": col["header"],
                                  "factor": f}

        chg_total, chg_xs, chg_meta = None, None, None
        if chg_idxs:
            chg_total, chg_xs, chg_meta = compute_phase("charge", chg_idxs)

        dis_total, dis_xs, dis_meta = None, None, None
        if dis_idxs:
            dis_total, dis_xs, dis_meta = compute_phase("discharge", dis_idxs)

        # "both" 行（汇总型：同一行同时有 charge 与 discharge 容量）
        if both_idxs or (not chg_idxs and not dis_idxs and (charge_col or discharge_col)):
            if charge_col:
                cvals = [rows[i]["_cap"].get(charge_col["header"]) for i in idxs]
                cvals = [v for v in cvals if v is not None]
                if cvals:
                    total_raw = max(abs(v) for v in cvals) if (max(cvals) - min(cvals)) <= 1e-9 * (max(abs(v) for v in cvals) or 1) else phase_capacity(cvals, counting_mode_cfg)[0]
                    f = col_factor(charge_col) or 1.0
                    if chg_total is None or (chg_total == 0 and total_raw):
                        chg_total = total_raw * f
                        chg_meta = {"unit": charge_col["unit"], "mode": "summary", "resets": 0,
                                    "col": charge_col["header"], "factor": f}
            if discharge_col:
                dvals = [rows[i]["_cap"].get(discharge_col["header"]) for i in idxs]
                dvals = [v for v in dvals if v is not None]
                if dvals:
                    total_raw = max(abs(v) for v in dvals) if (max(dvals) - min(dvals)) <= 1e-9 * (max(abs(v) for v in dvals) or 1) else phase_capacity(dvals, counting_mode_cfg)[0]
                    f = col_factor(discharge_col) or 1.0
                    if dis_total is None or (dis_total == 0 and total_raw):
                        dis_total = total_raw * f
                        dis_meta = {"unit": discharge_col["unit"], "mode": "summary", "resets": 0,
                                    "col": discharge_col["header"], "factor": f}

        rec_cyc["charge_capacity"] = round(chg_total, 6) if chg_total is not None else None
        rec_cyc["discharge_capacity"] = round(dis_total, 6) if dis_total is not None else None
        rec_cyc["charge_step_rows"] = len(chg_idxs)
        rec_cyc["discharge_step_rows"] = len(dis_idxs)
        rec_cyc["charge_mode"] = chg_meta.get("mode") if chg_meta else None
        rec_cyc["discharge_mode"] = dis_meta.get("mode") if dis_meta else None
        rec_cyc["charge_unit_raw"] = chg_meta.get("unit") if chg_meta else None
        rec_cyc["discharge_unit_raw"] = dis_meta.get("unit") if dis_meta else None

        # ---- 电压曲线（选中的循环稍后筛选） ----
        prof = {"cycle": cyc, "charge": [], "discharge": []}
        for phase, p_idxs, xs, meta in (("charge", chg_idxs, chg_xs, chg_meta),
                                        ("discharge", dis_idxs, dis_xs, dis_meta)):
            if not p_idxs or xs is None or not roles.get("voltage"):
                continue
            vunit = detect_voltage_unit(roles["voltage"]) or cfg.get("voltage_unit_hint") or "V"
            pts = []
            for j, i in enumerate(p_idxs):
                x = xs[j] if j < len(xs) else None
                v = parse_number(rows[i].get("voltage"))
                if x is None or v is None:
                    continue
                if vunit == "mV":
                    v = v / 1000.0
                elif vunit == "kV":
                    v = v * 1000.0
                pts.append((x, v))
            if pts:
                prof[phase] = [[round(x, 6), round(v, 6)] for x, v in pts]
        if prof["charge"] or prof["discharge"]:
            profile_records.append(prof)
        cycle_records.append(rec_cyc)

    # 目标/选中循环
    if not cycle_records:
        raise ValueError("no cycles computed from CSV")

    # ---- 缺失策略 ----
    policy = cfg["missing_policy"]
    cyc_list = [r["cycle"] for r in cycle_records]
    charge_arr = [r["charge_capacity"] for r in cycle_records]
    discharge_arr = [r["discharge_capacity"] for r in cycle_records]

    def _interp(arr):
        out = list(arr)
        idxs = [i for i, v in enumerate(out) if v is not None]
        if len(idxs) < 2:
            return out, []
        filled = []
        for a, b in zip(idxs[:-1], idxs[1:]):
            if b - a > 1:
                for k in range(a + 1, b):
                    t = (k - a) / (b - a)
                    out[k] = out[a] + (out[b] - out[a]) * t
                    filled.append(cyc_list[k])
        return out, filled

    if policy == "interpolate":
        charge_arr, filled_c = _interp(charge_arr)
        discharge_arr, filled_d = _interp(discharge_arr)
        missing["interpolated_cycles"] = sorted(set(filled_c + filled_d))
    elif policy == "hold":
        last = None
        held = []
        for i, v in enumerate(charge_arr):
            if v is None:
                if last is not None:
                    charge_arr[i] = last
                    held.append(cyc_list[i])
            else:
                last = v
        last = None
        for i, v in enumerate(discharge_arr):
            if v is None:
                if last is not None:
                    discharge_arr[i] = last
                    held.append(cyc_list[i])
            else:
                last = v
        missing["held_cycles"] = sorted(set(held))

    # 记录缺失
    for r, c, d in zip(cycle_records, charge_arr, discharge_arr):
        r["charge_capacity_raw"] = r["charge_capacity"]
        r["discharge_capacity_raw"] = r["discharge_capacity"]
        r["charge_capacity"] = round(c, 6) if c is not None else None
        r["discharge_capacity"] = round(d, 6) if d is not None else None
    if policy == "drop":
        dropped = []
        for r, c, d in zip(cycle_records, charge_arr, discharge_arr):
            if c is None or d is None:
                dropped.append(r["cycle"])
                r["charge_capacity"] = None
                r["discharge_capacity"] = None
        missing["dropped_cycles"] = dropped
    for r in cycle_records:
        miss = []
        if r["charge_capacity"] is None or r["charge_capacity"] == 0:
            if r["charge_capacity"] is None:
                miss.append("charge")
                missing["missing_charge"].append(r["cycle"])
        if r["discharge_capacity"] is None:
            miss.append("discharge")
            missing["missing_discharge"].append(r["cycle"])
        if miss:
            missing["incomplete_cycles"].append({"cycle": r["cycle"], "missing": miss})
        r["missing"] = miss

    # ---- CE ----
    num_key = cfg["ce_numerator"]
    den_key = cfg["ce_denominator"]
    for r in cycle_records:
        q = {"charge": r["charge_capacity"], "discharge": r["discharge_capacity"]}
        a, b = q.get(num_key), q.get(den_key)
        if a is not None and b is not None and b != 0:
            r["ce_percent"] = round(a / b * 100.0, 6)
        else:
            r["ce_percent"] = None

    # ---- 保持率 ----
    basis = cfg["capacity_basis"]
    basis_vals = [r["charge_capacity"] if basis == "charge" else r["discharge_capacity"] for r in cycle_records]
    for r, bv in zip(cycle_records, basis_vals):
        r["capacity_used"] = bv
    avail = [(r["cycle"], bv) for r, bv in zip(cycle_records, basis_vals) if bv is not None]
    base_cfg = cfg["retention_baseline"]
    baseline_cycle = None
    baseline_note = None
    if avail:
        if base_cfg == "first":
            baseline_cycle = avail[0][0]
            baseline_note = "first available cycle"
        elif base_cfg == "max":
            baseline_cycle = max(avail, key=lambda x: x[1])[0]
            baseline_note = "cycle of maximum capacity"
        elif base_cfg == "last":
            baseline_cycle = avail[-1][0]
            baseline_note = "last available cycle"
        else:
            target = int(base_cfg)
            if any(c == target for c, _ in avail):
                baseline_cycle = target
                baseline_note = "configured cycle"
            else:
                lower = [c for c, _ in avail if c <= target]
                higher = [c for c, _ in avail if c > target]
                if lower:
                    baseline_cycle = lower[-1]
                    baseline_note = f"configured cycle {target} missing; using nearest lower available {baseline_cycle}"
                elif higher:
                    baseline_cycle = higher[0]
                    baseline_note = f"configured cycle {target} missing; using nearest higher available {baseline_cycle}"
                else:
                    baseline_cycle = avail[0][0]
                    baseline_note = "configured baseline missing; using first available"
        if baseline_note and "missing" in baseline_note:
            warnings.append(f"retention baseline: {baseline_note}")
        base_val = next(v for c, v in avail if c == baseline_cycle)
        for r in cycle_records:
            if r["capacity_used"] is not None and base_val not in (None, 0):
                r["retention_percent"] = round(r["capacity_used"] / base_val * 100.0, 6)
            else:
                r["retention_percent"] = None
        baseline_capacity = base_val
    else:
        baseline_capacity = None
        for r in cycle_records:
            r["retention_percent"] = None
        warnings.append("no capacity values for configured capacity type; retention cannot be computed")

    # ---- 目标循环的可达值 ----
    target_cfg = cfg.get("target_cycle")
    if target_cfg is None:
        target_cfg = cycle_records[-1]["cycle"]
    within = [r for r in cycle_records if r["cycle"] <= target_cfg]
    target_eval = None
    if within:
        exact = [r for r in within if r["cycle"] == target_cfg]
        if exact and exact[0]["capacity_used"] is not None:
            target_eval = exact[0]
        else:
            cands = [r for r in within if r["capacity_used"] is not None]
            if cands:
                target_eval = cands[-1]
                if target_eval["cycle"] != target_cfg:
                    warnings.append(f"target cycle {target_cfg} has no {basis} capacity; using cycle {target_eval['cycle']}")
            else:
                target_eval = within[-1]
                warnings.append(f"no capacity at or before target cycle {target_cfg} for configured type")
    else:
        warnings.append(f"no cycles <= target cycle {target_cfg}; target cycle not evaluated")

    # ---- 选充放电曲线循环 ----
    if cfg.get("profile_cycles"):
        wanted = list(cfg["profile_cycles"])
    elif cfg.get("n_profile_cycles"):
        n = max(1, int(cfg["n_profile_cycles"]))
        avail_cycles = [r["cycle"] for r in cycle_records if r.get("charge_step_rows", 0) or r.get("discharge_step_rows", 0)]
        if n == 1:
            wanted = avail_cycles[:1]
        else:
            if len(avail_cycles) <= n:
                wanted = avail_cycles
            else:
                step = (len(avail_cycles) - 1) / (n - 1)
                wanted = [avail_cycles[int(round(i * step))] for i in range(n)]
                wanted = sorted(set(wanted))
    else:
        avail_cycles = [p["cycle"] for p in profile_records if p.get("charge") or p.get("discharge")]
        if not avail_cycles:
            wanted = []
        elif len(avail_cycles) <= 3:
            wanted = avail_cycles
        else:
            first, last = avail_cycles[0], avail_cycles[-1]
            mid = avail_cycles[len(avail_cycles) // 2]
            wanted = sorted(set([first, mid, last]))
    wanted = [c for c in wanted if c <= target_cfg]
    profiles_out = [p for p in profile_records if p["cycle"] in wanted]
    # 对每个选中循环确认曲线存在
    missing_profiles = [c for c in wanted if not any(p["cycle"] == c for p in profiles_out)]
    if missing_profiles:
        warnings.append(f"profile cycles without voltage/capacity data: {missing_profiles}")

    # ---- 汇总体积 ----
    # 只保留到 target 的循环（已如此）
    n = len(cycle_records)
    complete = [r["cycle"] for r in cycle_records if r["charge_capacity"] is not None and r["discharge_capacity"] is not None]
    incomplete = [r["cycle"] for r in cycle_records if r["charge_capacity"] is None or r["discharge_capacity"] is None]
    ce_vals = [r["ce_percent"] for r in cycle_records if r["ce_percent"] is not None]
    ret_vals = [r["retention_percent"] for r in cycle_records if r["retention_percent"] is not None]

    metrics = {
        "n_cycles": n,
        "n_complete_cycles": len(complete),
        "n_incomplete_cycles": len(incomplete),
        "cycle_min": cycle_records[0]["cycle"] if cycle_records else None,
        "cycle_max": cycle_records[-1]["cycle"] if cycle_records else None,
        "target_cycle": target_cfg,
        "target_cycle_evaluated": target_eval["cycle"] if target_eval else None,
        "baseline_cycle": baseline_cycle,
        "baseline_note": baseline_note,
        "baseline_capacity": round(baseline_capacity, 6) if isinstance(baseline_capacity, (int, float)) else None,
        "retention_at_target_percent": (round(target_eval["retention_percent"], 4)
                                        if target_eval and target_eval["retention_percent"] is not None else None),
        "capacity_at_target": (round(target_eval["capacity_used"], 6)
                               if target_eval and target_eval["capacity_used"] is not None else None),
        "ce_at_target_percent": (round(target_eval["ce_percent"], 4)
                                 if target_eval and target_eval["ce_percent"] is not None else None),
        "mean_ce_percent": round(sum(ce_vals) / len(ce_vals), 4) if ce_vals else None,
        "first_ce_percent": round(next((r["ce_percent"] for r in cycle_records if r["ce_percent"] is not None), 0), 4) if ce_vals else None,
        "mean_retention_percent": round(sum(ret_vals) / len(ret_vals), 4) if ret_vals else None,
        "capacity_type": basis,
        "capacity_unit": unit_label,
        "ce_definition": f"{num_key}/{den_key}",
        "ce_numerator": num_key,
        "ce_denominator": den_key,
        "missing_policy": policy,
        "profile_cycles": sorted(p["cycle"] for p in profiles_out),
    }

    units = {
        "capacity": unit_label,
        "capacity_axis_label": {"specific": "Specific capacity (mAh g⁻¹)",
                                "absolute": "Capacity (mAh)",
                                "areal": "Areal capacity (mAh cm⁻²)"}[target_kind],
        "voltage": detect_voltage_unit(roles.get("voltage") or "") or cfg.get("voltage_unit_hint") or "V",
        "mass": cfg.get("active_mass_unit"),
        "mass_mg": cfg.get("active_mass_mg"),
        "source_capacity_units": sorted({u for u in units_used if u}),
        "assumptions": assumptions + ([cfg["mass_assumption"]] if cfg.get("mass_assumption") else []),
    }

    data_summary = {
        "rows": len(rows),
        "header": header,
        "mapped_roles": {k: v for k, v in roles.items() if v},
        "capacity_strategy": strategy,
        "capacity_columns": [{"header": c["header"], "phase": c["phase"], "unit": c["unit"]} for c in cap_cols],
        "selected_capacity_columns": {k: (v["header"] if isinstance(v, dict) else v) for k, v in (colinfo or {}).items() if v},
        "unit_row_skipped": skipped_unit_row,
        "step_values": sorted({str(r.get("step")) for r in rows if r.get("step") is not None})[:30],
        "phase_row_counts": step_counts,
        "numbering": {"base": base, "offset": offset, "sequential": sequential,
                      "source": cfg.get("numbering_source")},
    }

    return {
        "cycle_records": cycle_records,
        "profiles": profiles_out,
        "metrics": metrics,
        "units": units,
        "missing": missing,
        "warnings": warnings,
        "data_summary": data_summary,
        "config": cfg,
    }


def summarize_target(cycle_records, cfg):
    """在 settle 之后再算一遍 target 相关指标（供绘图与外部复用）。"""
    return None
