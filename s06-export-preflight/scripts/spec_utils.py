#!/usr/bin/env python3
"""规格 JSON 的容错读取工具（标准库）。

隐藏案例的字段命名可能与 SKILL.md 的示例不同；本模块把所有键归一化后按
别名表查找，并保留原始键路径，供 preflight.json 记录。
"""
from __future__ import annotations

import json
import re


_CJK_MAP = [
    ("文件名", "filename"), ("目标文件名", "targetfilename"), ("输出文件", "outputfile"),
    ("格式", "format"), ("宽", "width"), ("高", "height"), ("尺寸", "size"),
    ("分辨率", "dpi"), ("颜色模式", "colormode"), ("色彩空间", "colorspace"),
    ("压缩", "compression"), ("字体嵌入", "fontembed"), ("字体", "font"),
    ("透明度", "transparency"), ("透明", "transparent"), ("线宽", "linewidth"),
    ("字号", "fontsize"), ("文件大小", "filesize"), ("大小", "size"),
    ("最大", "max"), ("最小", "min"), ("物理", "physical"), ("目标", "target"),
    ("图稿", "figure"), ("输出", "output"), ("保留矢量", "keepvector"),
    ("矢量", "vector"), ("背景", "background"), ("嵌入", "embed"), ("单位", "unit"),
]


def _norm(key: str) -> str:
    s = str(key).lower()
    for zh, en in _CJK_MAP:
        s = s.replace(zh, en)
    return re.sub(r"[^a-z0-9]+", "", s)


def load_json(path: str):
    with open(path, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def flatten(obj, prefix: str = ""):
    """把嵌套 dict/list 展平成 [(path, value)]，list 用 [i] 标注路径。"""
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{prefix}.{k}" if prefix else str(k)
            out.extend(flatten(v, p))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            p = f"{prefix}[{i}]"
            out.extend(flatten(v, p))
    else:
        out.append((prefix, obj))
    return out


class Spec:
    """别名查找 + 单位换算。所有查询都返回 (value, source_path) 或 (None, None)。"""

    def __init__(self, data, source_name: str = ""):
        self.data = data if isinstance(data, (dict, list)) else {}
        self.source = source_name
        self.flat = flatten(self.data)
        self.leaves = {}
        for path, value in self.flat:
            leaf = path.split(".")[-1]
            leaf = re.sub(r"\[\d+\]$", "", leaf)
            self.leaves.setdefault(_norm(leaf), []).append((path, value))
        self.used = set()

    # ---- 原始键查找 -------------------------------------------------
    def find(self, names, mark: bool = True):
        if isinstance(names, str):
            names = [names]
        for name in names:
            n = _norm(name)
            if n in self.leaves:
                path, value = self.leaves[n][0]
                if value not in (None, ""):
                    if mark:
                        self.used.add(path)
                        if "[" in path:
                            for p2, _v2 in self.leaves.get(n, []):
                                self.used.add(p2)
                    return value, path
        # 次级：叶子键包含别名（仅当没有精确命中时）
        stems = ("line", "stroke", "font", "file", "tick", "border", "marker", "spine",
                 "width", "height", "size", "dpi", "color", "colour", "transparent", "fill")
        for name in names:
            n = _norm(name)
            if len(n) < 6:
                continue
            alias_bound = n.startswith(("min", "max"))
            alias_stems = {x for x in stems if x in n}
            for leaf_norm in sorted(self.leaves, key=len):
                leaf_bound = leaf_norm.startswith(("min", "max"))
                if leaf_bound != alias_bound:
                    continue
                leaf_stems = {x for x in stems if x in leaf_norm}
                if leaf_stems - alias_stems:
                    continue
                if n in leaf_norm:
                    path, value = self.leaves[leaf_norm][0]
                    if value not in (None, ""):
                        if mark:
                            self.used.add(path)
                            if "[" in path:
                                for p2, _v2 in self.leaves.get(leaf_norm, []):
                                    self.used.add(p2)
                        return value, path
        return None, None

    def find_path(self, path: str):
        """按完整路径（如 requirements.dpi）取值。"""
        for p, v in self.flat:
            if _norm(p) == _norm(path):
                self.used.add(p)
                return v, p
        return None, None

    def find_bool(self, names):
        v, p = self.find(names)
        if v is None:
            return None, None
        if isinstance(v, str):
            return v.strip().lower() in ("1", "true", "yes", "y", "on", "是", "需要"), p
        return bool(v), p

    def find_number(self, names):
        v, p = self.find(names)
        if v is None:
            return None, None
        if isinstance(v, (int, float)):
            return float(v), p
        m = re.search(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", str(v))
        return (float(m.group()) if m else None), p


# ---- 单位换算 ---------------------------------------------------------
def _unit_factor_to_mm(unit: str):
    u = (unit or "").strip().lower()
    u = u.replace("µ", "u").replace("μ", "u")
    table = {
        "mm": 1.0, "millimeter": 1.0, "millimeters": 1.0, "毫米": 1.0,
        "cm": 10.0, "centimeter": 10.0, "centimeters": 10.0, "厘米": 10.0,
        "m": 1000.0, "meter": 1000.0, "meters": 1000.0, "米": 1000.0,
        "in": 25.4, "inch": 25.4, "inches": 25.4, "英寸": 25.4,
        "pt": 25.4 / 72.0, "point": 25.4 / 72.0, "points": 25.4 / 72.0,
        "px": None,  # 需要 dpi 才能换算
        "pixel": None, "pixels": None, "像素": None,
    }
    return table.get(u)


def as_length_mm(value, key: str = "", dpi: float | None = None):
    """把长度字段换算成 mm。key 里的 _mm/_cm/_in/_inch/_px 后缀优先。"""
    if value is None:
        return None
    k = _norm(key)
    unit = None
    if isinstance(value, str):
        m = re.search(r"([a-zA-Zµμ]+|毫米|厘米|英寸|像素)", value)
        if m:
            unit = m.group(1)
        m = re.search(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", value)
        if not m:
            return None
        num = float(m.group())
    elif isinstance(value, (int, float)):
        num = float(value)
    elif isinstance(value, (list, tuple)) and value and isinstance(value[0], (int, float)):
        num = float(value[0])
    else:
        return None

    if unit is None:
        if k.endswith("mm") or "millimeter" in k:
            unit = "mm"
        elif k.endswith("cm"):
            unit = "cm"
        elif k.endswith("in") or k.endswith("inch") or "inches" in k:
            unit = "in"
        elif k.endswith("pt") or "point" in k:
            unit = "pt"
        elif k.endswith("px") or "pixel" in k:
            unit = "px"
        elif "毫米" in k:
            unit = "mm"
        elif "厘米" in k:
            unit = "cm"
        elif "英寸" in k:
            unit = "in"
    if unit is None:
        # 无单位的裸数字：按常见约定（> 20 视为 mm，<= 20 视为 inch）
        if num > 20:
            return num
        return num * 25.4
    factor = _unit_factor_to_mm(unit)
    if factor is None:  # px
        if not dpi:
            return None
        return num / float(dpi) * 25.4
    return num * factor


def as_dpi(value, key: str = ""):
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        nums = [v for v in value if isinstance(v, (int, float))]
        return float(nums[0]) if nums else None
    if isinstance(value, dict):
        for k in ("x", "horizontal", "dpi", "value"):
            if isinstance(value.get(k), (int, float)):
                return float(value[k])
        return None
    if isinstance(value, (int, float)):
        return float(value)
    m = re.search(r"[-+]?\d*\.?\d+", str(value))
    return float(m.group()) if m else None
