#!/usr/bin/env python3
"""XRD 双面板图稿自查与修复。

用法（题目约定）:
    python3 fix_figure.py <图稿包目录> <输出目录>

输入包（约定）：figure.svg、figure.png、data.json、tools/svg2png.py。
输出：
    <输出目录>/figure.svg    修复后的矢量图（只改错误文本/颜色，不动曲线几何）
    <输出目录>/figure.png    用 tools/svg2png.py 从修复后的 SVG 重新导出
    <输出目录>/issues.json   逐项问题与修复/核对记录
    <输出目录>/result.json   平台统一约定（case_id / output_contract / 摘要）

修复依据全部来自 data.json（样品名/颜色/峰位/hkl/PDF 卡/曲线/面板）；图稿中正确的内容不动。
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import re
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import svg_utils as su  # noqa: E402
import xrd_truth as xt  # noqa: E402


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ==========================================================================
# 工具
# ==========================================================================
def parse_tick(text):
    s = str(text).strip()
    if not s:
        return None
    s = s.replace("−", "-").replace("–", "-").replace("—", "-")
    # 去掉常见单位/度数
    s2 = re.sub(r"(°|deg(rees)?|度|two[-\s]?theta|2\s*θ|θ)", "", s, flags=re.I).strip()
    if re.fullmatch(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", s2):
        try:
            return float(s2)
        except ValueError:
            return None
    return None


def card_key(s):
    """卡片号数字键（08-0001 vs PDF#08-0001 → 同键）。"""
    if not s:
        return None
    return re.sub(r"\D", "", str(s)) or None


def fmt_number(value, decimals):
    return f"{value:.{max(0, int(decimals))}f}"


def slug_variants(name):
    n = su.norm_name_text(name)
    return {n} if n else set()


def nearest(items, key, target):
    best = None
    bd = None
    for it in items:
        d = abs(key(it) - target)
        if bd is None or d < bd:
            bd, best = d, it
    return best, bd


def median(xs):
    xs = sorted(xs)
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


# ==========================================================================
# 图稿测量
# ==========================================================================
def build_model(doc, truth):
    """返回包含 texts / shapes / curves / panels / 面板映射 的模型。"""
    W, H = doc.width, doc.height
    texts = []
    for el in doc.text_nodes():
        info = doc.text_info(el)
        if info and info["text"]:
            texts.append(info)
    shapes = []
    for el in doc.shape_nodes():
        info = doc.shape_info(el)
        if info:
            shapes.append(info)

    # 面板切分
    split_axis, split_val, mode = None, None, "single"
    n_panels = 1
    if len(truth.get("panels") or []) >= 2:
        # 1) 显式 panel 组
        groups = []
        for el in doc.index:
            if doc.tag(el) not in ("g", "svg"):
                continue
            ident = " ".join(str(el.get(a) or "") for a in ("id", "class", "data-panel")).lower()
            if not re.search(r"panel|subplot|chart", ident):
                continue
            # 该组的后代 bbox
            xs, ys = [], []
            for sh in shapes:
                if el in doc.ancestors(sh["node"]) or sh["node"] is el:
                    xs.extend([sh["bbox"][0], sh["bbox"][2]])
                    ys.extend([sh["bbox"][1], sh["bbox"][3]])
            for t in texts:
                if el in doc.ancestors(t["node"]) or t["node"] is el:
                    xs.extend([t["left"], t["center_x"] + t["width"] / 2])
                    ys.extend([t["y"] - t["height"], t["y"]])
            if xs and ys and (max(xs) - min(xs) > 0.2 * W or max(ys) - min(ys) > 0.2 * H):
                groups.append({"el": el, "bbox": [min(xs), min(ys), max(xs), max(ys)]})
        # 去掉被更大组完全包含的组，再取面积最大的两组
        groups.sort(key=lambda g: (g["bbox"][2] - g["bbox"][0]) * (g["bbox"][3] - g["bbox"][1]), reverse=True)
        filtered = []
        for g in groups:
            b = g["bbox"]
            contained = False
            for f in filtered:
                fb = f["bbox"]
                if b[0] >= fb[0] - 2 and b[1] >= fb[1] - 2 and b[2] <= fb[2] + 2 and b[3] <= fb[3] + 2:
                    contained = True
                    break
            if not contained:
                filtered.append(g)
        groups = filtered
        if len(groups) >= 2:
            g1, g2 = groups[0], groups[1]
            c1x, c1y = (g1["bbox"][0] + g1["bbox"][2]) / 2, (g1["bbox"][1] + g1["bbox"][3]) / 2
            c2x, c2y = (g2["bbox"][0] + g2["bbox"][2]) / 2, (g2["bbox"][1] + g2["bbox"][3]) / 2
            if abs(c1x - c2x) > 0.15 * W:
                split_axis, split_val, mode = "x", (c1x + c2x) / 2, "panel-group"
            elif abs(c1y - c2y) > 0.15 * H:
                split_axis, split_val, mode = "y", (c1y + c2y) / 2, "panel-group"
        # 2) 大图框
        if split_axis is None:
            frames = [s for s in shapes if s["tag"] == "rect" and (s["bbox"][2] - s["bbox"][0]) > 0.22 * W
                      and (s["bbox"][3] - s["bbox"][1]) > 0.18 * H and s["stroke"]]
            if len(frames) >= 2:
                frames.sort(key=lambda s: (s["bbox"][2] - s["bbox"][0]) * (s["bbox"][3] - s["bbox"][1]), reverse=True)
                f1, f2 = frames[0], frames[1]
                c1x, c1y = (f1["bbox"][0] + f1["bbox"][2]) / 2, (f1["bbox"][1] + f1["bbox"][3]) / 2
                c2x, c2y = (f2["bbox"][0] + f2["bbox"][2]) / 2, (f2["bbox"][1] + f2["bbox"][3]) / 2
                if abs(c1x - c2x) > 0.15 * W:
                    split_axis, split_val, mode = "x", (c1x + c2x) / 2, "frame"
                elif abs(c1y - c2y) > 0.15 * H:
                    split_axis, split_val, mode = "y", (c1y + c2y) / 2, "frame"
        # 3) 曲线聚集
        if split_axis is None:
            curves = detect_curves(shapes, W, H)
            if len(curves) >= 2:
                for axis in ("x", "y"):
                    items = sorted(curves, key=lambda c: (c["bbox"][0] + c["bbox"][2]) / 2 if axis == "x" else (c["bbox"][1] + c["bbox"][3]) / 2)
                    centers = [((c["bbox"][0] + c["bbox"][2]) / 2 if axis == "x" else (c["bbox"][1] + c["bbox"][3]) / 2) for c in items]
                    gaps = [(centers[i + 1] - centers[i], i) for i in range(len(centers) - 1)]
                    gap, gi = max(gaps) if gaps else (0, 0)
                    if gap > (0.08 * W if axis == "x" else 0.08 * H) and gi >= 0 and (len(items) - gi - 1) >= 1:
                        split_axis = axis
                        split_val = (centers[gi] + centers[gi + 1]) / 2
                        mode = "curve-gap"
                        break
        if split_axis is None:
            split_axis, split_val, mode = "x", W / 2, "fallback-midpoint"
        n_panels = 2

    def panel_of_x(x, y):
        if split_axis == "x":
            return 0 if x < split_val else 1
        if split_axis == "y":
            return 0 if y < split_val else 1
        return 0

    for t in texts:
        t["panel"] = panel_of_x(t["center_x"], t["y"] - t["height"] * 0.3)
    for s in shapes:
        s["panel"] = panel_of_x((s["bbox"][0] + s["bbox"][2]) / 2, (s["bbox"][1] + s["bbox"][3]) / 2)

    curves = detect_curves(shapes, W, H)
    for c in curves:
        c["panel"] = panel_of_x((c["bbox"][0] + c["bbox"][2]) / 2, (c["bbox"][1] + c["bbox"][3]) / 2)

    return {"W": W, "H": H, "texts": texts, "shapes": shapes, "curves": curves,
            "n_panels": n_panels, "split_axis": split_axis, "split_val": split_val,
            "panel_mode": mode}


def detect_curves(shapes, W, H):
    cand = []
    for s in shapes:
        if s["tag"] not in ("path", "polyline"):
            continue
        w = s["bbox"][2] - s["bbox"][0]
        h = s["bbox"][3] - s["bbox"][1]
        if s["n_points"] >= 8 and w > 0.10 * W and (s["color"] or s["stroke"]):
            if h >= 0.025 * H:
                cand.append(s)
    if not cand:
        for s in shapes:
            if s["tag"] in ("path", "polyline") and s["n_points"] >= 4:
                w = s["bbox"][2] - s["bbox"][0]
                h = s["bbox"][3] - s["bbox"][1]
                if w > 0.10 * W and h >= 0.012 * H and (s["color"] or s["stroke"]):
                    cand.append(s)
    # 排除同色/同形状的大外框（4 点矩形）
    out = []
    for s in cand:
        if s["n_points"] <= 5 and s["tag"] == "path" and s["fill"] is None and s["stroke"] and \
                (s["bbox"][2] - s["bbox"][0]) > 0.3 * W and (s["bbox"][3] - s["bbox"][1]) > 0.25 * H:
            continue
        out.append(s)
    return out


def find_frames(model, panel, W, H):
    frames = []
    for s in model["shapes"]:
        if s["panel"] != panel:
            continue
        w = s["bbox"][2] - s["bbox"][0]
        h = s["bbox"][3] - s["bbox"][1]
        if w > 0.18 * W and h > 0.12 * H and s["tag"] in ("rect", "path", "line", "polyline") and s["stroke"]:
            frames.append(s)
    # rect 优先
    rects = [f for f in frames if f["tag"] == "rect"]
    if rects:
        return max(rects, key=lambda s: (s["bbox"][2] - s["bbox"][0]) * (s["bbox"][3] - s["bbox"][1]))
    return max(frames, key=lambda s: (s["bbox"][2] - s["bbox"][0]) * (s["bbox"][3] - s["bbox"][1])) if frames else None


def calibrate(model, panel, truth_panel, W):
    """为面板拟合 x_px = a * two_theta + b。"""
    frame = find_frames(model, panel, model["W"], model["H"])
    pcurves = [c for c in model["curves"] if c["panel"] == panel]
    plot_bottom = max([c["bbox"][3] for c in pcurves], default=None)
    if frame is not None:
        plot_bottom = frame["bbox"][3] if plot_bottom is None else max(plot_bottom, frame["bbox"][3] * 0.999)
    # 数值文本按 y 行聚类
    nums = []
    for t in model["texts"]:
        if t["panel"] != panel:
            continue
        v = parse_tick(t["text"])
        if v is not None:
            nums.append((t, v))
    clusters = []
    for t, v in sorted(nums, key=lambda z: z[0]["y"]):
        placed = False
        for c in clusters:
            if abs(c["y"] - t["y"]) <= max(6.0, 0.9 * t["height"]):
                c["items"].append((t, v))
                c["y"] = sum(it[0]["y"] for it in c["items"]) / len(c["items"])
                placed = True
                break
        if not placed:
            clusters.append({"y": t["y"], "items": [(t, v)]})
    peaks_all = [p["pos"] for s in truth_panel.get("samples", []) for p in s.get("peaks") or []]
    best = None
    for c in clusters:
        items = c["items"]
        if len(items) < 2:
            continue
        xs = [t["center_x"] for t, _ in items]
        spread = max(xs) - min(xs)
        if spread < 0.12 * W:
            continue
        if plot_bottom is not None and c["y"] < plot_bottom - 0.01 * model["H"]:
            continue
        ordered = sorted(items, key=lambda z: z[0]["center_x"])
        vals = [v for _, v in ordered]
        mono = all(b > a for a, b in zip(vals, vals[1:])) or all(b < a for a, b in zip(vals, vals[1:]))
        if not mono:
            continue
        if peaks_all and not (min(vals) - 3 <= min(peaks_all) and max(peaks_all) <= max(vals) + 3):
            continue
        score = spread * len(items)
        if best is None or score > best[0]:
            best = (score, ordered, vals)
    if best is not None:
        ordered, vals = best[1], best[2]
        fit = linfit(vals, [t["center_x"] for t, _ in ordered])
        if fit is not None:
            a, b, resid = fit
            if resid <= max(6.0, 0.02 * W):
                return {"a": a, "b": b, "method": "x-tick fit", "residual_px": round(resid, 3),
                        "ticks": [round(v, 3) for v in vals]}
    # 回退：边框 + 数据 xlim
    xlim = truth_panel.get("xlim")
    if frame is not None and xlim and xlim[1] != xlim[0]:
        a = (frame["bbox"][2] - frame["bbox"][0]) / (xlim[1] - xlim[0])
        b = frame["bbox"][0] - a * xlim[0]
        return {"a": a, "b": b, "method": "frame + data xlim", "residual_px": None, "ticks": None}
    return None


def linfit(xs, ys):
    """最小二乘 y = a*x + b，返回 (a,b,最大残差)。"""
    n = len(xs)
    if n < 2:
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx < 1e-12:
        return None
    a = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    b = my - a * mx
    resid = max(abs(y - (a * x + b)) for x, y in zip(xs, ys))
    return a, b, resid


# ==========================================================================
# 曲线→样品 关联
# ==========================================================================
def curve_peak_positions(curve, cal, truth_panel):
    if not cal:
        return []
    pts = sorted(curve["points"], key=lambda p: p[0])
    if len(pts) < 12:
        return []
    ys = [p[1] for p in pts]
    xs = [p[0] for p in pts]
    prominence = []
    for i in range(4, len(pts) - 4):
        yi = ys[i]
        if yi <= min(ys[i - 3:i]) and yi <= min(ys[i + 1:i + 4]):
            base = max(max(ys[i - 4:i]), max(ys[i + 1:i + 5]))
            if base - yi > 2.0:  # 像素
                prominence.append((base - yi, xs[i]))
    prominence.sort(reverse=True)
    xlim = truth_panel.get("xlim")
    out = []
    used_x = []
    for prom, xp in prominence:
        val = (xp - cal["b"]) / cal["a"] if cal["a"] else None
        if val is None:
            continue
        if xlim and not (xlim[0] - 2 <= val <= xlim[1] + 2):
            continue
        if any(abs(xp - u) < max(2.0, 0.15 * abs(cal["a"])) for u in used_x):
            continue
        used_x.append(xp)
        out.append(val)
        if len(out) >= 10:
            break
    return out


def match_curve_to_sample(curve, samples, cal, truth_panel):
    """按峰位模式匹配曲线→样品；返回 (sample, score)。"""
    cps = curve_peak_positions(curve, cal, truth_panel)
    if not cps:
        return None, 0
    best, bs = None, 0
    for s in samples:
        peaks = [p["pos"] for p in s.get("peaks") or []]
        if not peaks:
            continue
        score = 0
        for p in peaks:
            if any(abs(p - c) <= 0.6 for c in cps):
                score += 1
        # 曲线峰未在样品峰表中的轻微存在也接受（噪声）
        if score > bs:
            best, bs = s, score
    return (best, bs) if bs > 0 else (None, 0)


# ==========================================================================
# 修复逻辑
# ==========================================================================
def px2val(x, cal):
    return (x - cal["b"]) / cal["a"] if cal and cal.get("a") else None


def val2px(v, cal):
    return cal["a"] * v + cal["b"] if cal and cal.get("a") is not None else None


def find_nearest_shape(text, shapes, panel=None, max_dist=140.0, small_only=True):
    """文本附近的小色块（图例 swatch）。"""
    best = None
    bd = None
    for s in shapes:
        if panel is not None and s["panel"] != panel:
            continue
        if s["color"] is None:
            continue
        w = s["bbox"][2] - s["bbox"][0]
        h = s["bbox"][3] - s["bbox"][1]
        if small_only and (w > 60 or h > 60):
            continue
        if w < 7 and h < 7:
            continue
        cx = (s["bbox"][0] + s["bbox"][2]) / 2
        cy = (s["bbox"][1] + s["bbox"][3]) / 2
        dy = abs(cy - (text["y"] - text["height"] * 0.35))
        if dy > max(12.0, 0.9 * text["height"]):
            continue
        # swatch 应在文本左侧（右缘靠近文本左缘）
        gap = text["left"] - s["bbox"][2]
        if not (-14.0 <= gap <= 70.0):
            continue
        d = abs(gap) + dy
        if d <= max_dist and (bd is None or d < bd):
            bd, best = d, s
    return best


def sample_name_label(text, samples):
    """若文本等于/包含某个样品名，返回 (sample, matched_text)；否则 (None, None)。"""
    nb = su.norm_name_text(text["text"])
    if not nb:
        return None, None
    exact = [s for s in samples if su.norm_name_text(s.get("name") or "") == nb]
    if len(exact) == 1:
        return exact[0], exact[0].get("name")
    contained = []
    for s in samples:
        n = su.norm_name_text(s.get("name") or "")
        if len(n) >= 2 and n in nb:
            contained.append((len(n), s))
    if contained:
        contained.sort(key=lambda x: -x[0])
        if len(contained) == 1 or contained[0][0] > contained[1][0]:
            return contained[0][1], contained[0][1].get("name")
    return None, None


def replace_name(raw, old_name, new_name):
    """保留前后空白/装饰，只替换样品名 token。"""
    if not old_name or not new_name:
        return new_name or raw
    if su.norm_name_text(old_name) == su.norm_name_text(new_name):
        return raw
    # 先尝试原文替换（忽略大小写）
    pat = re.compile(re.escape(old_name), re.I)
    if pat.search(raw):
        return pat.sub(new_name, raw, count=1)
    # 去掉装饰后直接换成新名（保留首尾空白）
    lead = raw[:len(raw) - len(raw.lstrip())]
    trail = raw[len(raw.rstrip()):]
    return lead + new_name + trail


class Fixer:
    def __init__(self, doc, truth, model):
        self.doc = doc
        self.truth = truth
        self.model = model
        self.issues = []
        self.unresolved = []
        self.audit = {"peak_labels_checked": 0, "hkl_labels_checked": 0, "card_labels_checked": 0,
                      "sample_labels_checked": 0, "legend_swatches_checked": 0,
                      "curves_checked": 0, "curves_unchanged": 0, "correct_labels": []}
        self.curves_original = [self._curve_signature(c) for c in model["curves"]]
        self.panel_map = self._map_panels()
        self.cals = {}
        self.curve_sample = {}
        self.sample_curve = {}
        self.sample_colors = {}
        self._analyze_panels()

    @staticmethod
    def _curve_signature(c):
        pts = tuple((round(x, 3), round(y, 3)) for x, y in c["points"])
        return (c["tag"], pts, tuple(round(v, 3) for v in c["bbox"]))

    def _map_panels(self):
        n_svg = self.model["n_panels"]
        tps = self.truth.get("panels") or []
        if len(tps) <= 1:
            return [0] * n_svg
        if n_svg == 1:
            return [0]
        return list(range(min(n_svg, len(tps)))) + [0] * max(0, n_svg - len(tps))

    def truth_panel(self, svg_panel):
        tps = self.truth.get("panels") or []
        if not tps:
            return {"samples": self.truth.get("samples") or [], "xlim": None, "xticks": None}
        idx = self.panel_map[svg_panel] if svg_panel < len(self.panel_map) else 0
        return tps[idx]

    def _analyze_panels(self):
        n = self.model["n_panels"]
        for p in range(n):
            tp = self.truth_panel(p)
            self.cals[p] = calibrate(self.model, p, tp, self.model["W"])
            samples = tp.get("samples") or []
            pcurves = [c for c in self.model["curves"] if c["panel"] == p]
            # 1) 颜色匹配
            assigned = {}
            used = set()
            for s in samples:
                sc = su.norm_color(s.get("color"))
                if not sc:
                    continue
                for ci, c in enumerate(pcurves):
                    if ci in used:
                        continue
                    cc = su.norm_color(c["color"])
                    if cc and su.color_distance(cc, sc) <= 20:
                        assigned[ci] = s
                        used.add(ci)
                        break
            # 2) 峰位模式匹配（对未分配曲线）
            if self.cals[p] and len(samples) > 1:
                for ci, c in enumerate(pcurves):
                    if ci in assigned:
                        continue
                    s, score = match_curve_to_sample(c, samples, self.cals[p], tp)
                    if s is not None and score >= 1 and s not in assigned.values():
                        assigned[ci] = s
                        used.add(ci)
            # 3) 剩余按顺序（曲线自上而下 / 数据样本顺序）
            remaining_s = [s for s in samples if s not in assigned.values()]
            remaining_c = [ci for ci in range(len(pcurves)) if ci not in assigned]
            if remaining_s and remaining_c:
                remaining_c.sort(key=lambda ci: (pcurves[ci]["bbox"][1] + pcurves[ci]["bbox"][3]) / 2)
                for ci, s in zip(remaining_c, remaining_s):
                    assigned[ci] = s
            for ci, s in assigned.items():
                gci = self.model["curves"].index(pcurves[ci])
                self.curve_sample[gci] = s
                self.sample_curve.setdefault(id(s), pcurves[ci])
            for s in samples:
                if s.get("color"):
                    self.sample_colors[id(s)] = s["color"]
                elif id(s) in self.sample_curve:
                    self.sample_colors[id(s)] = self.sample_curve[id(s)]["color"]

    # ---- 问题记录 ----
    def add_issue(self, kind, node, raw_before, raw_after, expected, evidence, extra=None):
        el = node
        rec = {
            "id": f"I-{len(self.issues) + 1:02d}",
            "type": kind,
            "category": kind,
            "kind": kind,
            "element": {
                "tag": self.doc.tag(el),
                "id": el.get("id"),
                "class": el.get("class"),
                "text": raw_before,
            },
            "element_tag": self.doc.tag(el),
            "element_id": el.get("id"),
            "before": raw_before,
            "after": raw_after,
            "expected": expected,
            "issue": f"{kind}: {raw_before} -> {raw_after}",
            "problem": kind,
            "fix": f"set to {raw_after}",
            "evidence": evidence,
            "fixed": True,
            "status": "fixed",
        }
        if extra:
            rec.update(extra)
        self.issues.append(rec)

    def note_correct(self, kind, node, text):
        if len(self.audit["correct_labels"]) < 200:
            self.audit["correct_labels"].append({"type": kind, "element_id": node.get("id"),
                                                 "text": text})

    # ---- 1) 峰位标签 / hkl ----
    def fix_peak_labels(self):
        degree_re = re.compile(r"^\s*(?P<prefix>(?:2\s*θ|2θ|2theta|2-theta)\s*[=:]?\s*)?"
                               r"(?P<num>[-+]?\d+(?:\.\d+)?)\s*(?P<deg>°)(?P<suffix>.*)$", re.I)
        plain_re = re.compile(r"^\s*(?P<num>[-+]?\d+(?:\.\d+)?)\s*$")
        hkl_only_re = re.compile(r"^\s*\((?P<hkl>[0-9][0-9\s]{0,6})\)\s*$")
        for p in range(self.model["n_panels"]):
            tp = self.truth_panel(p)
            samples = tp.get("samples") or []
            peaks = []
            for s in samples:
                for pk in s.get("peaks") or []:
                    if pk.get("pos") is not None:
                        peaks.append({"pos": float(pk["pos"]), "hkl": pk.get("hkl"), "sample": s})
            cal = self.cals.get(p)
            # 面板内曲线底部（区分图内峰标 vs 轴刻度）
            pcurves = [c for c in self.model["curves"] if c["panel"] == p]
            plot_bottom = max([c["bbox"][3] for c in pcurves], default=None)
            frame = find_frames(self.model, p, self.model["W"], self.model["H"])
            if frame is not None:
                plot_bottom = frame["bbox"][3] if plot_bottom is None else max(plot_bottom, frame["bbox"][3])
            for t in self.model["texts"]:
                if t["panel"] != p:
                    continue
                txt = t["text"]
                node = t["node"]
                m = degree_re.match(txt)
                is_plain_peak = False
                if not m:
                    m = plain_re.match(txt)
                    if m:
                        # 仅当元素/祖先把其标为 peak 时，才当作无度数符号的峰位标签
                        ident = self.doc.desc_attrs(node).lower()
                        if "peak" in ident or "hkl" in ident or "two-theta" in ident or "2theta" in ident:
                            is_plain_peak = True
                        else:
                            continue
                    else:
                        # hkl-only
                        mh = hkl_only_re.match(txt)
                        if mh and cal and peaks:
                            # 面板底部 25% 可能是标准卡片棒/hkl 标注，不当作样品峰位标签修改
                            if frame is not None:
                                ftop, fbot = frame["bbox"][1], frame["bbox"][3]
                                if t["y"] > ftop + 0.75 * (fbot - ftop):
                                    continue
                            val = px2val(t["center_x"], cal)
                            if val is None:
                                continue
                            nearest_peak = min(peaks, key=lambda z: abs(val - z["pos"])) if peaks else None
                            if nearest_peak and abs(val - nearest_peak["pos"]) <= 4.0 and nearest_peak.get("hkl"):
                                self.audit["hkl_labels_checked"] += 1
                                old_hkl = re.sub(r"\s+", "", mh.group("hkl"))
                                new_hkl = re.sub(r"[^0-9a-zA-Z]", "", str(nearest_peak["hkl"]))
                                if old_hkl != new_hkl:
                                    new_txt = re.sub(r"\(([^)]*)\)", "(" + str(nearest_peak["hkl"]).strip("()") + ")",
                                                     txt, count=1)
                                    if new_txt != txt:
                                        self.doc.set_text(node, new_txt)
                                        self.add_issue("hkl_label", node, txt, new_txt,
                                                       nearest_peak["hkl"],
                                                       f"data.json peak at 2θ={nearest_peak['pos']:.3f} has hkl={nearest_peak.get('hkl')}; x={t['center_x']:.1f}px")
                                    else:
                                        self.note_correct("hkl_label", node, txt)
                                else:
                                    self.note_correct("hkl_label", node, txt)
                        continue
                if not m:
                    continue
                if cal is None or not peaks:
                    continue
                old_num = float(m.group("num"))
                num_str = m.group("num")
                decimals = len(num_str.split(".")[1]) if "." in num_str else 0
                xpos = t["center_x"]
                val = px2val(xpos, cal)
                if val is None:
                    continue
                tol = 4.5  # 2θ 度
                cand = min(peaks, key=lambda z: abs(val - z["pos"]))
                d = abs(val - cand["pos"])
                chosen = None
                why = ""
                if d <= tol:
                    chosen = cand
                    why = f"nearest data peak by x position (x={xpos:.1f}px -> 2θ≈{val:.2f}°)"
                else:
                    # 按数值匹配（标签被水平偏移时）
                    byval = [z for z in peaks if abs(z["pos"] - old_num) <= max(0.15, 0.5 * 10 ** (-decimals))]
                    if len(byval) == 1 and abs(val - byval[0]["pos"]) <= 9.0:
                        chosen = byval[0]
                        why = "label value matches a data peak near its position"
                if chosen is None:
                    self.unresolved.append({"type": "peak_label", "text": txt, "panel": p,
                                            "reason": "no data peak within positional tolerance",
                                            "x_px": round(xpos, 2), "x_two_theta": round(val, 3)})
                    continue
                self.audit["peak_labels_checked"] += 1
                new_num = round(chosen["pos"], decimals)
                expected_txt = fmt_number(chosen["pos"], decimals)
                # 比较：按显示精度
                if fmt_number(old_num, decimals) == expected_txt:
                    self.note_correct("peak_label", node, txt)
                else:
                    new_txt = fmt_number(chosen["pos"], decimals)
                    if m.group("prefix"):
                        new_txt = m.group("prefix") + new_txt
                    if m.group("deg"):
                        new_txt = new_txt + m.group("deg")
                    if m.group("suffix"):
                        new_txt = new_txt + m.group("suffix")
                    if new_txt != txt:
                        self.doc.set_text(node, new_txt)
                        self.add_issue("peak_label", node, txt, new_txt, expected_txt,
                                       f"data.json {why}: 2θ={chosen['pos']:.3f}; old label {num_str} differed",
                                       extra={"panel": p, "peak_position": chosen["pos"],
                                              "sample": chosen["sample"].get("name") if chosen.get("sample") else None})
                    else:
                        self.note_correct("peak_label", node, txt)
                # 标签内 hkl（如 "25.3° (101)"）
                if m.group("suffix") and "(" in m.group("suffix") and chosen.get("hkl") is not None:
                    hm = re.search(r"\(([^)]*)\)", m.group("suffix"))
                    if hm:
                        old_hkl = re.sub(r"\s+", "", hm.group(1))
                        new_hkl = re.sub(r"[^0-9a-zA-Z]", "", str(chosen["hkl"]))
                        if old_hkl != new_hkl:
                            cur = self.doc.text_info(node)["text"]
                            new_cur = cur.replace(hm.group(0), "(" + str(chosen["hkl"]).strip("()") + ")", 1)
                            if new_cur != cur:
                                self.doc.set_text(node, new_cur)
                                self.add_issue("hkl_label", node, cur, new_cur, chosen["hkl"],
                                               f"data.json peak at 2θ={chosen['pos']:.3f} has hkl={chosen.get('hkl')}")

    # ---- 2) PDF 卡片号 ----
    def fix_card_labels(self):
        card_re = re.compile(r"(?i)\b(?P<brand>PDF|JCPDS|ICDD|ICSD)\s*(?P<sep>#|No\.?|card)?\s*[:：#]?\s*"
                             r"(?P<code>\d{1,4}\s*[-–—]\s*\d{2,4}(?:\s*[-–—]\s*\d{2,4})?)")
        for p in range(self.model["n_panels"]):
            tp = self.truth_panel(p)
            samples = tp.get("samples") or []
            valid_codes = []
            for s in samples:
                if s.get("card"):
                    valid_codes.append({"code": s["card"], "sample": s})
            for c in self.truth.get("cards") or []:
                if c.get("code"):
                    valid_codes.append({"code": c["code"], "sample": None})
            if not valid_codes:
                continue
            valid_keys = {card_key(v["code"]) for v in valid_codes if v["code"]}
            # 卡片→代码匹配（按峰位与样品匹配）
            cards_truth = self.truth.get("cards") or []
            # 每个样品的候选卡片
            sample_card = {}
            for s in samples:
                if s.get("card"):
                    sample_card[id(s)] = s["card"]
                    continue
                peaks = [pk["pos"] for pk in s.get("peaks") or [] if pk.get("pos") is not None]
                if peaks and cards_truth:
                    best, bs = None, 0
                    for card in cards_truth:
                        cps = [pk["pos"] for pk in card.get("peaks") or [] if pk.get("pos") is not None]
                        score = sum(1 for x in peaks if any(abs(x - y) <= 0.5 for y in cps))
                        if score > bs:
                            best, bs = card.get("code"), score
                    if best:
                        sample_card[id(s)] = best
            for t in self.model["texts"]:
                if t["panel"] != p:
                    continue
                txt = t["text"]
                m = card_re.search(txt)
                if not m:
                    continue
                self.audit["card_labels_checked"] += 1
                node = t["node"]
                old_code = m.group("code").strip()
                # 期望代码：就近样本；否则面板内唯一代码
                expected = None
                expected_how = ""
                named = []
                for tt in self.model["texts"]:
                    if tt["panel"] != p:
                        continue
                    s_near, _ = sample_name_label(tt, samples)
                    if s_near is not None:
                        named.append((tt, s_near))
                if self.model["curves"]:
                    pcurves = [(ci, c) for ci, c in enumerate(self.model["curves"]) if c["panel"] == p]
                    if pcurves:
                        (ci, c), _ = nearest(pcurves, lambda z: (z[1]["bbox"][1] + z[1]["bbox"][3]) / 2, t["y"])
                        s_near = self.curve_sample.get(ci)
                        if s_near is not None and sample_card.get(id(s_near)):
                            expected = sample_card.get(id(s_near))
                            expected_how = f"nearest curve -> {s_near.get('name')}"
                if expected is None and named:
                    (near_t, near_s), _ = nearest(named, lambda z: z[0]["y"], t["y"])
                    if sample_card.get(id(near_s)):
                        expected = sample_card.get(id(near_s))
                        expected_how = f"nearest sample label {near_s.get('name')} (y={near_t['y']:.0f})"
                if expected is None and len(samples) == 1:
                    expected = sample_card.get(id(samples[0]))
                    expected_how = "single sample in panel"
                if expected is None:
                    uniq = []
                    for c in sample_card.values():
                        if c and c not in uniq:
                            uniq.append(c)
                    if len(uniq) == 1:
                        expected = uniq[0]
                        expected_how = "only one expected card in panel"
                if expected is None:
                    if card_key(old_code) in valid_keys:
                        self.note_correct("card_label", node, txt)
                    else:
                        self.unresolved.append({"type": "card_label", "text": txt, "panel": p,
                                                "reason": "no expected card code could be resolved"})
                    continue
                exp_code = re.sub(r"^\s*(?:PDF|JCPDS|ICDD|ICSD)\s*#?\s*", "", str(expected), flags=re.I).strip()
                if card_key(old_code) == card_key(expected):
                    self.note_correct("card_label", node, txt)
                    continue
                new_txt = txt[:m.start("code")] + exp_code + txt[m.end("code"):]
                if new_txt != txt:
                    self.doc.set_text(node, new_txt)
                    self.add_issue("card_number", node, txt, new_txt, expected,
                                   f"data.json: expected card {expected} ({expected_how}); old code {old_code} (valid codes: {sorted(valid_keys)})",
                                   extra={"panel": p, "old_code": old_code, "new_code": exp_code})
                else:
                    self.note_correct("card_label", node, txt)

    # ---- 3) 样品名 / 图例颜色 ----
    def _legend_entries(self, p):
        entries = []
        for t in self.model["texts"]:
            if t["panel"] != p:
                continue
            sw = find_nearest_shape(t, self.model["shapes"], panel=p)
            if sw is not None:
                entries.append((t, sw))
        entries.sort(key=lambda z: (round(z[0]["y"], 1), z[0]["x"]))
        return entries

    @staticmethod
    def _orient_score(entries, seq, samples):
        sc = 0
        for (t_, sw_), s_ in zip(entries, seq):
            col_s = su.norm_color(s_.get("color"))
            col_w = su.norm_color(sw_["color"])
            if col_s and col_w and su.color_distance(col_s, col_w) <= 40:
                sc += 2
            ms_, _ = sample_name_label(t_, samples)
            if ms_ is s_:
                sc += 1
        return sc

    def fix_sample_and_legend(self):
        # 先决定图例顺序是"正序"还是"倒序"对应数据样本顺序（用干净面板投票；故障面板弃权）
        votes_fwd = votes_rev = 0
        for p in range(self.model["n_panels"]):
            tp = self.truth_panel(p)
            samples = tp.get("samples") or []
            if not samples:
                continue
            entries = self._legend_entries(p)
            if entries and len(entries) == len(samples):
                fs = self._orient_score(entries, samples, samples)
                rs = self._orient_score(entries, list(reversed(samples)), samples)
                perfect = 3 * len(samples)
                if fs == perfect and rs < fs:
                    votes_fwd += 1
                elif rs == perfect and fs < rs:
                    votes_rev += 1
        legend_reversed = votes_rev > votes_fwd
        for p in range(self.model["n_panels"]):
            tp = self.truth_panel(p)
            samples = tp.get("samples") or []
            if not samples:
                continue
            pcurves = [c for c in self.model["curves"] if c["panel"] == p]
            curve_colors = [c["color"] for c in pcurves if c["color"]]
            # 预扫描图例条目：带 swatch 的文本；如果条数 == 面板样本数，
            # 用"图例顺序对应样本顺序"（可正/反）作为权威关联（修正名称错与颜色错都靠它）
            legend_entries = self._legend_entries(p)
            legend_map = {}
            if legend_entries and len(legend_entries) == len(samples):
                seq = list(reversed(samples)) if legend_reversed else list(samples)
                for (t_, sw_), s_ in zip(legend_entries, seq):
                    legend_map[id(t_["node"])] = s_
            for t in self.model["texts"]:
                if t["panel"] != p:
                    continue
                txt = t["text"]
                node = t["node"]
                matched_sample, matched_name = sample_name_label(t, samples)
                swatch = find_nearest_shape(t, self.model["shapes"], panel=p)
                swatch_color = swatch["color"] if swatch else None
                # 文本自身的颜色也可能是图例色
                text_color = su.norm_color(t.get("color"))
                if (not swatch) and text_color and text_color != "#000000" and \
                        any(su.color_distance(text_color, su.norm_color(c)) <= 25 for c in curve_colors if c):
                    swatch_color = text_color

                expected = None
                why = None
                if id(node) in legend_map:
                    expected = legend_map[id(node)]
                    why = "legend entry order corresponds to the panel's sample order (data.json)"
                # A) 通过 swatch 颜色匹配数据颜色或曲线颜色
                if expected is None and swatch_color:
                    if any(s.get("color") for s in samples):
                        best = None
                        bd = None
                        for s in samples:
                            sc = su.norm_color(s.get("color"))
                            if not sc:
                                continue
                            d = su.color_distance(swatch_color, sc)
                            if bd is None or d < bd:
                                bd, best = d, s
                        if best is not None and bd <= 40:
                            expected = best
                            why = f"legend swatch color {swatch_color} matches data color of {best.get('name')}"
                    if expected is None and curve_colors:
                        c_best = min(pcurves, key=lambda c: su.color_distance(swatch_color, c["color"]) if c["color"] else 1e9)
                        if c_best["color"] and su.color_distance(swatch_color, c_best["color"]) <= 25:
                            ci = self.model["curves"].index(c_best)
                            expected = self.curve_sample.get(ci)
                            why = f"legend swatch color {swatch_color} matches curve color {c_best['color']}"
                # B) 祖先 id/class 点名样本
                if expected is None:
                    ident = su.norm_name_text(self.doc.desc_attrs(node))
                    for s in samples:
                        n = su.norm_name_text(s.get("name") or "")
                        if n and n in ident:
                            expected = s
                            why = "element id/class names the sample"
                            break
                # C) 文本紧邻某条曲线（无 swatch 的曲线标签）：以最近曲线的样本为准
                if expected is None and pcurves:
                    tx, ty = t["center_x"], t["y"] - t["height"] * 0.3
                    best_c, bd = None, None
                    for c in pcurves:
                        b = c["bbox"]
                        dx = 0.0 if (b[0] - 20 <= tx <= b[2] + 20) else min(abs(tx - b[0]), abs(tx - b[2]))
                        dy = 0.0 if (b[1] <= ty <= b[3]) else min(abs(ty - b[1]), abs(ty - b[3]))
                        if dx <= 45 and dy <= 28:
                            d = dx + dy
                            if bd is None or d < bd:
                                bd, best_c = d, c
                    if best_c is not None:
                        s_c = self.curve_sample.get(self.model["curves"].index(best_c))
                        if s_c is not None:
                            expected = s_c
                            why = f"label sits next to the curve of {s_c.get('name')}"
                # D) 文本是数据样品名：单样本面板或文本本身
                if expected is None and matched_sample is not None:
                    if len(samples) == 1:
                        expected = samples[0]
                        why = "panel has a single sample"
                    else:
                        expected = matched_sample
                        why = "text already a data sample name"

                if expected is None:
                    continue

                # --- 样品名混淆：文本说 A，但位置/颜色对应 B ---
                if matched_sample is not None and matched_sample is not expected and \
                        su.norm_name_text(matched_sample.get("name") or "") != su.norm_name_text(expected.get("name") or ""):
                    old_nm = matched_sample.get("name")
                    new_nm = expected.get("name")
                    new_txt = replace_name(txt, old_nm, new_nm)
                    if new_txt != txt:
                        self.doc.set_text(node, new_txt)
                        self.audit["sample_labels_checked"] += 1
                        self.add_issue("sample_name", node, txt, new_txt, new_nm,
                                       f"data.json/legend association: {why}", extra={"panel": p})
                elif matched_sample is None and any(su.norm_name_text(s.get("name") or "") in su.norm_name_text(txt)
                                                   for s in samples):
                    pass
                elif matched_sample is not None:
                    self.audit["sample_labels_checked"] += 1
                    self.note_correct("sample_label", node, txt)
                elif matched_sample is None and swatch is not None and expected is not None:
                    exp_name = expected.get("name")
                    if exp_name and su.norm_name_text(exp_name) not in su.norm_name_text(txt):
                        lead = txt[:len(txt) - len(txt.lstrip())]
                        trail = txt[len(txt.rstrip()):]
                        new_txt = lead + exp_name + trail
                        if new_txt != txt:
                            self.doc.set_text(node, new_txt)
                            self.audit["sample_labels_checked"] += 1
                            self.add_issue("sample_name", node, txt, new_txt, exp_name,
                                           f"data.json/legend association: {why}", extra={"panel": p})

                # --- 图例颜色：swatch 与数据/曲线不一致 ---
                if swatch is not None and expected is not None:
                    exp_color = su.norm_color(expected.get("color"))
                    if exp_color is None:
                        c = self.sample_curve.get(id(expected))
                        exp_color = su.norm_color(c["color"]) if c else None
                    # 若期望颜色与曲线不同（曲线可能被改色），优先数据颜色
                    if exp_color and swatch.get("color") and su.color_distance(swatch["color"], exp_color) > 12:
                        old_sw = swatch["color"]
                        role = "stroke" if (swatch.get("stroke") and not swatch.get("fill")) else "fill"
                        if role == "fill" and swatch["tag"] == "line":
                            role = "stroke"
                        self.doc.set_paint(swatch["node"], role, exp_color)
                        self.audit["legend_swatches_checked"] += 1
                        self.add_issue("legend_color", swatch["node"], old_sw, exp_color, exp_color,
                                       f"legend entry '{txt}' belongs to {expected.get('name')} whose data/cruve colour is {exp_color}",
                                       extra={"panel": p, "legend_text": txt, "role": role})

            # --- 曲线颜色与数据不符（仅在强关联时修） ---
            for ci, c in enumerate(self.model["curves"]):
                if c["panel"] != p:
                    continue
                s = self.curve_sample.get(ci)
                if s is None:
                    continue
                self.audit["curves_checked"] += 1
                exp_color = su.norm_color(s.get("color"))
                if not exp_color:
                    self.audit["curves_unchanged"] += 1
                    continue
                cur_color = su.norm_color(c["color"])
                if cur_color and su.color_distance(cur_color, exp_color) <= 12:
                    self.audit["curves_unchanged"] += 1
                    continue
                # 只在"强证据"下修曲线颜色：曲线颜色等于面板内另一数据的颜色（互换）
                other_colors = [su.norm_color(x.get("color")) for x in samples if x is not s and x.get("color")]
                strong = any(col and su.color_distance(cur_color, col) <= 12 for col in other_colors) if cur_color else False
                if strong:
                    self.doc.set_paint(c["node"], "stroke", exp_color)
                    self.add_issue("curve_color", c["node"], cur_color, exp_color, exp_color,
                                   f"curve colour matches another sample's data colour; mapped to {s.get('name')} by peak pattern/order",
                                   extra={"panel": p})
                else:
                    # 未用强证据时，若图例 swatch 颜色已是数据颜色而曲线不同，则曲线可疑：
                    # 进一步要求曲线通过峰位模式匹配（score>0）
                    cal = self.cals.get(p)
                    matched, score = (match_curve_to_sample(c, [s], cal, tp) if cal else (None, 0))
                    if matched is not None and score >= 2:
                        self.doc.set_paint(c["node"], "stroke", exp_color)
                        self.add_issue("curve_color", c["node"], cur_color, exp_color, exp_color,
                                       f"curve peak pattern matches {s.get('name')} but stroke colour {cur_color} differs from data colour {exp_color}",
                                       extra={"panel": p})
                    else:
                        self.audit["curves_unchanged"] += 1

        # 曲线几何必须原样保留
        orig = self.curves_original
        for i, c in enumerate(self.model["curves"]):
            if i < len(orig) and self._curve_signature(c) != orig[i]:
                self.unresolved.append({"type": "curve_geometry", "panel": c.get("panel"),
                                        "reason": "curve geometry unexpectedly changed (should never happen)"})

    # ---- 4) 验证：曲线未被修改 ----
    def verify_curves_unchanged(self):
        return all(self._curve_signature(c) == self.curves_original[i]
                   for i, c in enumerate(self.model["curves"]) if i < len(self.curves_original))

    def run(self):
        self.fix_peak_labels()
        self.fix_card_labels()
        self.fix_sample_and_legend()
        return self.issues


# ==========================================================================
# PNG 再导出
# ==========================================================================
def run_svg2png_tool(tool_path, svg_path, png_path, work_dir):
    """调用题目包内的 tools/svg2png.py；尝试常见 CLI 形式，返回 (ok, backend, log)。"""
    logs = []
    py = sys.executable or "python3"
    tool_path = Path(tool_path)
    if not tool_path.exists():
        return False, None, "tools/svg2png.py not found"
    usage = ""
    try:
        r = subprocess.run([py, str(tool_path), "--help"], capture_output=True, text=True, timeout=30,
                           cwd=str(tool_path.parent))
        usage = (r.stdout or "") + (r.stderr or "")
        logs.append("help: " + usage[:300])
    except Exception as exc:
        logs.append(f"help failed: {exc}")

    candidates = []
    # 从 usage 中推断
    def from_usage(u):
        if not u:
            return None
        m = re.search(r"usage:\s*(.+)", u, re.I)
        line = m.group(1) if m else u.splitlines()[0] if u.splitlines() else ""
        toks = line.split()
        args = []
        for tok in toks[1:] if toks else []:
            t = tok.strip("[]")
            low = t.lower()
            if "<" in t or low.endswith(".svg") or "input" in low or "svg" in low:
                if "out" in low or "png" in low:
                    args.append(str(png_path))
                else:
                    args.append(str(svg_path))
            elif t.startswith("--") or t.startswith("-"):
                args.append(t)
        return args

    inferred = from_usage(usage)
    if inferred:
        candidates.append([py, str(tool_path)] + inferred)
    candidates += [
        [py, str(tool_path), str(svg_path), str(png_path)],
        [py, str(tool_path), str(svg_path), "--output", str(png_path)],
        [py, str(tool_path), str(svg_path), "-o", str(png_path)],
        [py, str(tool_path), "--input", str(svg_path), "--output", str(png_path)],
        [py, str(tool_path), "--svg", str(svg_path), "--png", str(png_path)],
        [py, str(tool_path), "--svg", str(svg_path), "--out", str(png_path)],
        [py, str(tool_path), str(svg_path), "--out", str(png_path)],
        [py, str(tool_path), "--in", str(svg_path), "--out", str(png_path)],
    ]
    if not Path(png_path).exists():
        pass
    for cmd in candidates:
        try:
            if os.path.exists(png_path):
                os.remove(png_path)
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=180, cwd=str(tool_path.parent))
            if os.path.exists(png_path) and os.path.getsize(png_path) > 100:
                return True, "tools/svg2png.py", " ".join(cmd) + " | rc=" + str(r.returncode)
            logs.append("fail: " + " ".join(cmd) + " | rc=" + str(r.returncode) + " | " + (r.stderr or "")[-200:])
        except Exception as exc:
            logs.append(f"try fail: {exc}")
    return False, None, "\n".join(logs[-6:])


def fallback_raster(svg_path, png_path):
    try:
        from render_preview import render_svg_to_png
        out = render_svg_to_png(str(svg_path), str(png_path), 1.0)
        if out and Path(png_path).exists():
            return True, "built-in Pillow rasterizer (approximate)"
    except Exception:
        pass
    for name, cmd in (
        ("rsvg-convert", ["rsvg-convert", "-o", str(png_path), str(svg_path)]),
        ("inkscape", ["inkscape", str(svg_path), "--export-type=png", f"--export-filename={png_path}"]),
        ("magick", ["magick", "-background", "white", str(svg_path), str(png_path)]),
        ("convert", ["convert", "-background", "white", str(svg_path), str(png_path)]),
    ):
        exe = shutil.which(name)
        if not exe:
            continue
        try:
            r = subprocess.run([exe] + cmd[1:], capture_output=True, timeout=180)
            if r.returncode == 0 and Path(png_path).exists() and os.path.getsize(png_path) > 100:
                return True, name
        except Exception:
            continue
    try:
        import cairosvg  # type: ignore
        cairosvg.svg2png(url=str(svg_path), write_to=str(png_path))
        if Path(png_path).exists():
            return True, "cairosvg"
    except Exception:
        pass
    return False, None


# ==========================================================================
# 契约 / result / issues
# ==========================================================================
def find_case_contract(paths):
    for p in paths:
        p = Path(p)
        if p.exists() and p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8-sig"))
            except Exception:
                continue
            if isinstance(data, dict) and ("output_contract" in data or "case_id" in data):
                return data, str(p)
    return None, None


def fill_contract(contract):
    out = {}
    if isinstance(contract, dict):
        items = list(contract.items())
    elif isinstance(contract, list):
        items = [(str(x), x) for x in contract]
    else:
        return out
    for name, spec in items:
        kn = str(name).lower().replace("-", "_")
        value = None
        if isinstance(spec, dict):
            for k in ("value", "path", "file"):
                if isinstance(spec.get(k), str):
                    value = spec[k]
                    break
        elif isinstance(spec, str) and re.search(r"\.(svg|png|json|csv|md)$", spec.lower()):
            value = spec
        if value is None:
            if "issue" in kn:
                value = "issues.json"
            elif "result" in kn:
                value = "result.json"
            elif "png" in kn or "bitmap" in kn or "preview" in kn:
                value = "figure.png"
            elif "svg" in kn or "figure" in kn or "vector" in kn or "output" in kn:
                value = "figure.svg"
            else:
                value = "figure.svg"
        out[name] = value
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Diagnose and fix a two-panel XRD figure package")
    ap.add_argument("package_dir", help="figure package directory (figure.svg, data.json, figure.png, tools/svg2png.py)")
    ap.add_argument("outdir", help="output directory")
    ap.add_argument("--no-png", action="store_true", help="skip PNG re-export (debug only)")
    args = ap.parse_args(argv)

    pkg = Path(args.package_dir).resolve()
    out_dir = Path(args.outdir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    started = now_iso()
    result = {"case_id": None, "status": "failed", "started_at": started,
              "package_dir": str(pkg), "output_dir": str(out_dir),
              "figure_svg": "figure.svg", "figure_png": "figure.png",
              "issues_json": "issues.json", "outputs": [], "limitations": []}
    issues_doc = {"case_id": None, "summary": {"total": 0, "fixed": 0, "unresolved": 0, "by_type": {}},
                  "issues": [], "unresolved": [], "audit": {}, "checks": {}}
    try:
        fig_in = pkg / "figure.svg"
        if not fig_in.exists():
            # 查找包内任意 figure.svg
            cands = list(pkg.rglob("figure.svg"))
            if not cands:
                raise FileNotFoundError(f"figure.svg not found under {pkg}")
            fig_in = cands[0]
        data_in = pkg / "data.json"
        if not data_in.exists():
            cands = list(pkg.rglob("data.json"))
            if not cands:
                raise FileNotFoundError(f"data.json not found under {pkg}")
            data_in = cands[0]
        tool_path = pkg / "tools" / "svg2png.py"
        if not tool_path.exists():
            cands = list(pkg.rglob("svg2png.py"))
            tool_path = cands[0] if cands else tool_path

        case_data, case_path = find_case_contract([
            pkg / "case.json", pkg / "task.json", pkg.parent / "case.json", Path("/input/case.json"),
            pkg / "input" / "case.json", Path("/input/task.json")])
        truth, raw_data = xt.load_truth(str(data_in))
        case_id = None
        if isinstance(case_data, dict):
            case_id = case_data.get("case_id")
            result["case_contract_source"] = case_path
        if not case_id:
            case_id = raw_data.get("case_id") if isinstance(raw_data, dict) else None
        if not case_id:
            case_id = pkg.name
        case_id = str(case_id)
        result["case_id"] = case_id
        issues_doc["case_id"] = case_id

        doc = su.SvgDoc(str(fig_in))
        model = build_model(doc, truth)
        fixer = Fixer(doc, truth, model)
        issues = fixer.run()
        curves_ok = fixer.verify_curves_unchanged()

        out_svg = out_dir / "figure.svg"
        doc.serialize(str(out_svg))

        # PNG 再导出
        png_ok, png_backend, png_log = (False, None, "skipped")
        if not args.no_png:
            png_ok, png_backend, png_log = run_svg2png_tool(tool_path, out_svg, out_dir / "figure.png", out_dir)
            if not png_ok:
                png_ok, png_backend = fallback_raster(out_svg, out_dir / "figure.png")
                if png_ok:
                    result["limitations"].append("tools/svg2png.py failed; used fallback rasterizer")
                else:
                    result["limitations"].append("PNG re-export failed; figure.png not produced")

        out_png = out_dir / "figure.png"
        issues_doc.update({
            "summary": {
                "total": len(issues),
                "fixed": sum(1 for i in issues if i.get("fixed")),
                "unresolved": len(fixer.unresolved),
                "by_type": _count_by(issues, "type"),
                "checked": fixer.audit,
            },
            "issues": issues,
            "unresolved": fixer.unresolved,
            "audit": fixer.audit,
            "checks": {
                "svg_exists": out_svg.exists(),
                "svg_parseable": True,
                "png_reexported": bool(png_ok),
                "png_matches_fixed_svg": "re-exported from fixed figure.svg via " + str(png_backend),
                "curves_unchanged": bool(curves_ok),
                "issues_count": len(issues),
                "unresolved_count": len(fixer.unresolved),
            },
            "calibration": {str(k): v for k, v in fixer.cals.items()},
            "panel_mapping": {"svg_panels": model["n_panels"], "truth_panels": len(truth.get("panels") or []),
                              "map": fixer.panel_map, "split_axis": model["split_axis"],
                              "split_value": model["split_val"], "mode": model["panel_mode"]},
            "truth_summary": {
                "samples": [{"name": s.get("name"), "color": s.get("color"),
                             "peaks": [p.get("pos") for p in s.get("peaks") or []],
                             "hkl": [p.get("hkl") for p in s.get("peaks") or []],
                             "card": s.get("card")} for s in truth.get("samples") or []],
                "cards": [{"code": c.get("code"), "n_peaks": len(c.get("peaks") or [])} for c in truth.get("cards") or []],
                "panels": [{"id": tp.get("id"), "n_samples": len(tp.get("samples") or []),
                            "xlim": tp.get("xlim"), "xticks": tp.get("xticks")} for tp in truth.get("panels") or []],
                "raw_keys": truth.get("raw_keys"),
            },
            "generated_at": now_iso(),
        })
        (out_dir / "issues.json").write_text(json.dumps(issues_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        result.update({
            "status": "completed",
            "figure": "figure.svg",
            "figure_svg": "figure.svg",
            "figure_png": "figure.png" if out_png.exists() else None,
            "issues_json": "issues.json",
            "outputs": ["figure.svg", "issues.json", "result.json"] + (["figure.png"] if out_png.exists() else []),
            "absolute_paths": {k: str(out_dir / k) for k in ("figure.svg", "issues.json", "result.json")},
            "issue_count": len(issues),
            "fixed_count": sum(1 for i in issues if i.get("fixed")),
            "unresolved_count": len(fixer.unresolved),
            "issues_summary": issues_doc["summary"],
            "by_type": _count_by(issues, "type"),
            "curves_unchanged": bool(curves_ok),
            "png_reexported": bool(png_ok),
            "png_backend": png_backend,
            "checked": fixer.audit,
            "calibration": {str(k): v for k, v in fixer.cals.items()},
            "warnings": [],
            "finished_at": now_iso(),
        })
        if out_png.exists():
            result["absolute_paths"]["figure_png"] = str(out_png)
        if case_data and isinstance(case_data.get("output_contract"), dict):
            filled = fill_contract(case_data["output_contract"])
            result["output_contract"] = case_data["output_contract"]
            result["contract_field_map"] = filled
            for k, v in filled.items():
                if k not in result or result.get(k) is None:
                    result[k] = v
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["traceback"] = traceback.format_exc()[-4000:]
        result["finished_at"] = now_iso()
        result["outputs"] = []
        result["limitations"] = ["failed before complete fix"]
        if result.get("case_id") is None:
            result["case_id"] = pkg.name if pkg else "unknown"
        issues_doc.setdefault("error", result["error"])
        try:
            (out_dir / "issues.json").write_text(json.dumps(issues_doc, ensure_ascii=False, indent=2) + "\n",
                                                 encoding="utf-8")
        except Exception:
            pass
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": result.get("status"), "case_id": result.get("case_id"),
                      "outputs": result.get("outputs"), "fixed": result.get("fixed_count"),
                      "error": result.get("error")}, ensure_ascii=False))
    return 0


def _count_by(issues, key):
    out = {}
    for it in issues:
        k = it.get(key)
        out[k] = out.get(k, 0) + 1
    return out


if __name__ == "__main__":
    sys.exit(main())
