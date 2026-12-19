#!/usr/bin/env python3
"""从 data.json 中容错抽取 XRD 真值：样品（名称/颜色/峰位/hkl/PDF 卡/曲线）、标准卡片、面板。

data.json 的字段命名未在题面固定，因此这里用"结构 + 字段别名"递归识别：
  * samples / patterns / traces / curves / series / spectra 下的 dict 列表（或按名称索引的 dict）
  * 根级平行表：sample_names + peaks/colors/pdf_cards 映射
  * panels / subplots / axes 下的 samples 引用与 xlim/xticks
  * cards / pdf_cards / references / standards 下的标准卡片（代码 + 峰位）
无法识别的字段不臆测；返回值中附带 raw_keys 供人工核对。
"""
from __future__ import annotations

import json
import re
from pathlib import Path


# --------------------------------------------------------------------------
# 键/字段工具
# --------------------------------------------------------------------------
def nk(s):
    s = str(s).lower()
    for a, b in (("2θ", "2theta"), ("₂", "2"), ("°", ""), ("（", "("), ("）", ")")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "", s)


NAME_KEYS = ("name", "samplename", "sample", "label", "id", "title", "legend", "displayname",
             "phasename", "phase", "material", "sampleid", "seriesname", "trace", "dataset",
             "formula", "compound", "materialname", "samplelabel", "sampletitle", "legendlabel",
             "namezh", "display")
COLOR_KEYS = ("color", "colour", "stroke", "linecolor", "curvecolor", "hex",
              "colorhex", "colourhex", "linecolour", "marker", "fill")
PEAK_KEYS = ("peaks", "peakpositions", "peaklist", "peakdata", "peaks2theta", "peak2theta",
             "twotheta", "twothetapeak", "positions", "reflections", "diffractionpeaks", "hkls",
             "peaktable", "markedpeaks", "peaklabels", "annotations", "dspacings", "hkl")
CARD_KEYS = ("pdf", "pdfcard", "card", "cardno", "cardnumber", "jcpds", "standardcard", "standard",
             "pdfnumber", "pdfno", "referencecard", "refcard", "icdd", "icsd", "cardcode",
             "pdfcode", "reference", "ref", "phaseid")
CURVE_KEYS = ("curve", "data", "trace", "pattern", "profile", "spectrum", "xy", "points",
              "values", "intensity", "intensities", "counts", "signal", "y", "xrd")
PANEL_KEYS = ("panel", "panelid", "panelindex", "panelname", "subplot", "axes", "axis", "group",
              "column", "col", "position")
XLIM_KEYS = ("xlim", "xrange", "xlimits", "domain", "twothetarange", "range", "xaxisrange", "xdomain")
XTICKS_KEYS = ("xticks", "xtick", "x_ticks", "tickvalues", "ticklabels", "xticksvalues", "xticklabels",
               "xtickpositions", "ticks")


def get_first(d, norms, want=("str", "any")):
    """在 dict 中按归一化键名找第一个匹配字段，返回 (key, value)。"""
    for k, v in d.items():
        if nk(k) in norms:
            if "str" in want and isinstance(v, str) and v.strip():
                return k, v
            if "any" in want:
                return k, v
    return None, None


def has_any_key(d, norms):
    return any(nk(k) in norms for k in d.keys())


def as_float(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        m = re.search(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", v)
        return float(m.group()) if m else None
    return None


def norm_pos(v):
    """从值里取 2θ 位置：数字 / [x,y] / dict / 字符串。"""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    if isinstance(v, str):
        return as_float(v)
    if isinstance(v, (list, tuple)) and v:
        return as_float(v[0])
    if isinstance(v, dict):
        for k in ("pos", "position", "two_theta", "twotheta", "2theta", "angle", "x", "deg",
                  "degrees", "theta", "center", "value", "peak"):
            for kk, vv in v.items():
                if nk(kk) in (k, k.replace("_", "")):
                    n = as_float(vv)
                    if n is not None:
                        return n
    return None


# --------------------------------------------------------------------------
# 峰位 / 卡片 / 曲线归一化
# --------------------------------------------------------------------------
def norm_peaks(value):
    """把各种峰位写法归一为 [{"pos": float, "hkl": str|None, "intensity": float|None, "card": str|None}]。"""
    out = []
    if value is None:
        return out

    def add(pos=None, hkl=None, intensity=None, card=None, label=None, **extra):
        if pos is None and label is not None:
            pos = as_float(label)
        if pos is None:
            return
        item = {"pos": round(float(pos), 6), "hkl": None if hkl is None else str(hkl).strip(),
                "intensity": as_float(intensity), "card": None if card is None else str(card).strip(),
                "label": label}
        out.append(item)

    if isinstance(value, dict):
        # 1) dict 里有数组（positions/two_theta + hkl/intensity）
        arrays = {}
        for k, v in value.items():
            if isinstance(v, (list, tuple)):
                arrays[nk(k)] = list(v)
        pos_arr = None
        for k in ("positions", "position", "twotheta", "two_theta".replace("_", ""), "2theta", "x",
                  "pos", "angles", "angle", "peaks", "peakpositions"):
            if k in arrays:
                pos_arr = arrays[k]
                break
        if pos_arr is not None:
            hkl_arr = None
            for k in ("hkls", "hkl", "indices", "index", "miller", "labels"):
                if k in arrays:
                    hkl_arr = arrays[k]
                    break
            int_arr = None
            for k in ("intensity", "intensities", "counts", "heights", "relativeintensity", "relint"):
                if k in arrays:
                    int_arr = arrays[k]
                    break
            for i, pv in enumerate(pos_arr):
                hkl = hkl_arr[i] if hkl_arr and i < len(hkl_arr) else None
                inten = int_arr[i] if int_arr and i < len(int_arr) else None
                add(pos=norm_pos(pv), hkl=hkl, intensity=inten)
            return out
        # 2) dict 映射 hkl->pos 或 label->pos
        for k, v in value.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                add(pos=float(v), hkl=k)
            elif isinstance(v, dict):
                p = norm_pos(v)
                if p is not None:
                    hkl = v.get("hkl") or v.get("index") or k
                    add(pos=p, hkl=hkl, intensity=v.get("intensity") or v.get("rel"), card=v.get("pdf") or v.get("card"))
        return out

    if isinstance(value, (list, tuple)):
        for item in value:
            if isinstance(item, (int, float)):
                add(pos=float(item))
            elif isinstance(item, dict):
                p = norm_pos(item)
                hkl = None
                inten = None
                card = None
                label = None
                for k, v in item.items():
                    kn = nk(k)
                    if kn in ("hkl", "hkls", "indices", "index", "miller", "hkil"):
                        hkl = v
                    elif kn in ("intensity", "intensities", "relativeintensity", "relint", "height", "counts"):
                        inten = v
                    elif kn in CARD_KEYS:
                        card = v
                    elif kn in ("label", "text", "caption"):
                        label = v
                # 峰位字段优先
                p2 = None
                for k, v in item.items():
                    if nk(k) in ("pos", "position", "twotheta", "2theta", "angle", "x", "deg",
                                 "degrees", "theta", "center", "value", "peak"):
                        p2 = as_float(v)
                        if p2 is not None:
                            break
                if p2 is None:
                    p2 = p
                add(pos=p2, hkl=hkl, intensity=inten, card=card, label=label)
            elif isinstance(item, str):
                add(pos=as_float(item), label=item)
        return out

    return out


def norm_code(v):
    """提取 PDF 卡片代码：'PDF#78-1234' / '78-1234' / {'code': ...} → '78-1234'（保留原串）。"""
    if v is None:
        return None
    if isinstance(v, dict):
        for k in ("code", "pdf", "card", "jcpds", "id", "name", "label", "value", "number"):
            for kk, vv in v.items():
                if nk(kk) == nk(k) and isinstance(vv, (str, int, float)):
                    return norm_code(str(vv))
        return None
    if isinstance(v, (list, tuple)):
        for item in v:
            c = norm_code(item)
            if c:
                return c
        return None
    s = str(v).strip()
    if not s:
        return None
    return s


def code_digits(code):
    """标准化用于比较：去掉前缀/空格，统一连字符。"""
    if code is None:
        return None
    s = str(code).strip()
    m = re.search(r"([0-9]{2,4})\s*[-–—]\s*([0-9]{2,4})", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    m = re.search(r"([0-9]{2,4})[-–—]([0-9]{2,4})", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    return re.sub(r"\s+", "", s)


def norm_color_value(v):
    if not isinstance(v, str):
        return None
    s = v.strip()
    if re.match(r"^#[0-9a-fA-F]{3,8}$", s):
        return s.lower()
    if re.match(r"^rgba?\s*\(", s, re.I):
        return s.lower()
    return None


def norm_curve(sample):
    """返回 [[x,y], ...] 或 []。"""
    def from_pair_list(lst):
        pts = []
        for p in lst:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                x, y = as_float(p[0]), as_float(p[1])
                if x is not None and y is not None:
                    pts.append([x, y])
            elif isinstance(p, dict):
                x = y = None
                for k, v in p.items():
                    if nk(k) in ("x", "twotheta", "2theta", "angle", "pos"):
                        x = as_float(v) if x is None else x
                    elif nk(k) in ("y", "intensity", "counts", "value", "signal"):
                        y = as_float(v) if y is None else y
                if x is not None and y is not None:
                    pts.append([x, y])
        return pts

    def from_dict(d):
        xs = ys = None
        for k, v in d.items():
            if isinstance(v, (list, tuple)):
                kn = nk(k)
                if kn in ("x", "twotheta", "2theta", "angles", "positions") and xs is None:
                    xs = [as_float(q) for q in v]
                elif kn in ("y", "intensity", "intensities", "counts", "signal", "values") and ys is None:
                    ys = [as_float(q) for q in v]
                elif kn in ("points", "xy", "curve"):
                    pts = from_pair_list(v)
                    if pts:
                        return pts
        if xs and ys and len(xs) == len(ys):
            return [[x, y] for x, y in zip(xs, ys) if x is not None and y is not None]
        return []

    for k, v in sample.items():
        if nk(k) in CURVE_KEYS:
            if isinstance(v, dict):
                pts = from_dict(v)
                if pts:
                    return pts
            elif isinstance(v, (list, tuple)):
                pts = from_pair_list(v)
                if pts:
                    return pts
    # 样本级 x/y
    xs = ys = None
    for k, v in sample.items():
        if isinstance(v, (list, tuple)):
            if nk(k) in ("x", "twotheta", "2theta", "angles") and xs is None:
                xs = [as_float(q) for q in v]
            elif nk(k) in ("y", "intensity", "intensities", "counts", "signal") and ys is None:
                ys = [as_float(q) for q in v]
    if xs and ys and len(xs) == len(ys):
        return [[x, y] for x, y in zip(xs, ys) if x is not None and y is not None]
    return []


# --------------------------------------------------------------------------
# 样品/面板/卡片
# --------------------------------------------------------------------------
def looks_like_sample(d):
    if not isinstance(d, dict) or not d:
        return False
    name = get_first(d, NAME_KEYS, want=("str",))[1]
    if not isinstance(name, str):
        return False
    peakish = has_any_key(d, PEAK_KEYS)
    colorish = has_any_key(d, COLOR_KEYS)
    curveish = has_any_key(d, CURVE_KEYS)
    cardish = has_any_key(d, CARD_KEYS)
    panelish = has_any_key(d, PANEL_KEYS) or has_any_key(d, XLIM_KEYS)
    return bool(peakish or cardish or (colorish and curveish) or (curveish and panelish) or (name and (colorish or curveish)))


def norm_sample(d, fallback_name=None):
    if not isinstance(d, dict):
        d = {"name": str(d)} if isinstance(d, str) else {}
    name = get_first(d, NAME_KEYS, want=("str",))[1] or fallback_name
    color = None
    for k, v in d.items():
        if nk(k) in COLOR_KEYS:
            c = norm_color_value(v)
            if c:
                color = c
                break
    if color is None:
        # 任意字符串字段里的 #hex（避开 pdf/name）
        for k, v in d.items():
            if nk(k) in CARD_KEYS or nk(k) in NAME_KEYS:
                continue
            c = norm_color_value(v)
            if c:
                color = c
                break
    peaks = []
    for k, v in d.items():
        if nk(k) in PEAK_KEYS:
            pk = norm_peaks(v)
            if pk:
                peaks = pk
                break
    if not peaks:
        # 峰位与 hkl 分列在样本级
        pos_vals = hkl_vals = int_vals = None
        for k, v in d.items():
            kn = nk(k)
            if kn in ("peakpositions", "positions", "twotheta", "two_theta", "2theta", "peakpos", "peakx"):
                if isinstance(v, (list, tuple)):
                    pos_vals = list(v)
            elif kn in ("hkls", "hkl", "indices", "peaklabels"):
                if isinstance(v, (list, tuple)):
                    hkl_vals = list(v)
            elif kn in ("intensities", "intensity", "counts", "heights"):
                if isinstance(v, (list, tuple)):
                    int_vals = list(v)
        if pos_vals:
            for i, pv in enumerate(pos_vals):
                peaks.append({"pos": norm_pos(pv),
                              "hkl": str(hkl_vals[i]) if hkl_vals and i < len(hkl_vals) else None,
                              "intensity": as_float(int_vals[i]) if int_vals and i < len(int_vals) else None,
                              "card": None, "label": None})
            peaks = [p for p in peaks if p["pos"] is not None]
    card = None
    for k, v in d.items():
        if nk(k) in CARD_KEYS:
            card = norm_code(v)
            if card:
                break
    panel = None
    for k, v in d.items():
        if nk(k) in PANEL_KEYS:
            panel = v
            break
    curve = norm_curve(d)
    xlim = None
    for k, v in d.items():
        if nk(k) in XLIM_KEYS and isinstance(v, (list, tuple)) and len(v) >= 2:
            a, b = as_float(v[0]), as_float(v[1])
            if a is not None and b is not None:
                xlim = [a, b]
                break
    xticks = None
    for k, v in d.items():
        if nk(k) in XTICKS_KEYS and isinstance(v, (list, tuple)) and all(as_float(q) is not None for q in v):
            xticks = [as_float(q) for q in v]
            break
    return {"name": name.strip() if isinstance(name, str) else None, "color": color, "peaks": peaks,
            "card": card, "panel": panel, "curve": curve, "xlim": xlim, "xticks": xticks,
            "raw": d}


def norm_card(d, key=None):
    if isinstance(d, (str, int, float)):
        return {"code": norm_code(str(d)), "peaks": []}
    if not isinstance(d, dict):
        return None
    code = None
    for k in ("code", "pdf", "card", "jcpds", "id", "name", "label", "number", "value"):
        for kk, vv in d.items():
            if nk(kk) == nk(k):
                if isinstance(vv, (str, int, float)):
                    code = norm_code(str(vv))
                    break
        if code:
            break
    if not code:
        code = norm_code(key)
    peaks = []
    for k, v in d.items():
        if nk(k) in PEAK_KEYS:
            pk = norm_peaks(v)
            if pk:
                peaks = pk
                break
    if not peaks:
        # 分列数组
        pos_vals = hkl_vals = None
        for k, v in d.items():
            kn = nk(k)
            if kn in ("positions", "twotheta", "2theta", "angles", "peaks", "pos") and isinstance(v, (list, tuple)):
                pos_vals = list(v)
            elif kn in ("hkls", "hkl", "indices", "labels") and isinstance(v, (list, tuple)):
                hkl_vals = list(v)
        if pos_vals:
            for i, pv in enumerate(pos_vals):
                p = norm_pos(pv)
                if p is not None:
                    peaks.append({"pos": p, "hkl": str(hkl_vals[i]) if hkl_vals and i < len(hkl_vals) else None,
                                  "intensity": None, "card": code, "label": None})
    return {"code": code, "peaks": peaks, "raw": d}


# --------------------------------------------------------------------------
# 顶层抽取
# --------------------------------------------------------------------------
def extract_truth(data):
    truth = {"samples": [], "panels": [], "cards": [], "raw_keys": sorted(data.keys()) if isinstance(data, dict) else []}
    if not isinstance(data, dict):
        return truth

    # ---------- 可能的外层包装 ----------
    root = data
    for wrapper in ("data", "content", "task", "input", "materials"):
        if wrapper in root and isinstance(root[wrapper], dict):
            inner = root[wrapper]
            if any(k in inner for k in ("samples", "panels", "cards", "peaks", "pdf_cards", "sample_names")):
                root = inner
                break

    # ---------- 1) 根级平行表 ----------
    names = None
    for k, v in root.items():
        if nk(k) in ("samplenames", "names", "sampleorder", "samplelist", "sampleids", "order", "samples") and isinstance(v, (list, tuple)):
            if v and all(isinstance(x, str) for x in v):
                names = [str(x) for x in v]
                break
    peaks_map = colors_map = cards_map = curves_map = None
    for k, v in root.items():
        kn = nk(k)
        if isinstance(v, dict):
            if kn in ("peaks", "peakpositions", "peakdata", "peakmap", "samplepeaks", "reflections"):
                peaks_map = v
            elif kn in ("colors", "colours", "samplecolors", "color", "palette", "samplecolours"):
                colors_map = v
            elif kn in ("pdfcards", "cards", "cardnumbers", "pdfnumbers", "standards", "references",
                        "jcpds", "pdfs", "samplecards", "standardcards"):
                cards_map = v
            elif kn in ("curves", "patterns", "traces", "series", "spectra", "data"):
                curves_map = v
    if names:
        for n in names:
            s = {"name": n}
            if peaks_map and n in peaks_map:
                s["peaks"] = peaks_map[n]
            if colors_map and n in colors_map:
                s["color"] = colors_map[n]
            if cards_map and n in cards_map:
                s["card"] = cards_map[n]
            if curves_map and n in curves_map:
                s["curve"] = curves_map[n]
            truth["samples"].append(norm_sample(s, fallback_name=n))

    # ---------- 2) 扫描 samples/patterns/... 列表或 map ----------
    found = []

    def scan_samples(obj, key_hint=None):
        if isinstance(obj, dict):
            # 该 dict 本身像 sample
            if looks_like_sample(obj):
                found.append(norm_sample(obj))
                return
            for k, v in obj.items():
                kn = nk(k)
                if isinstance(v, list):
                    if kn in ("samples", "patterns", "traces", "curves", "series", "spectra", "xrdpatterns",
                              "dataset", "datasets", "items", "entries", "lines"):
                        for item in v:
                            if isinstance(item, dict):
                                if looks_like_sample(item):
                                    found.append(norm_sample(item))
                                else:
                                    # 可能是面板式条目：里面再扫
                                    scan_samples(item)
                    elif kn in ("panels", "subplots", "axes", "charts", "figures", "xrdpanels"):
                        continue
                    else:
                        for item in v:
                            if isinstance(item, dict) and looks_like_sample(item):
                                # 仅在键名不像 cards/panels 时采纳
                                if not any(tok in kn for tok in ("card", "pdf", "peak", "tick", "limit", "panel", "error")):
                                    found.append(norm_sample(item))
                elif isinstance(v, dict):
                    if kn in ("samples", "patterns", "traces", "curves", "series", "spectra", "xrdpatterns"):
                        # map name -> sample dict
                        for name, item in v.items():
                            if isinstance(item, dict):
                                found.append(norm_sample(item, fallback_name=str(name)))
                    elif any(tok in kn for tok in ("card", "pdf", "jcpds", "standard", "reference", "peak",
                                                   "tick", "limit", "panel", "color", "colour", "palette",
                                                   "mapping", "meta", "config", "requirement")):
                        continue
                    else:
                        scan_samples(v)

    scan_samples(root)

    # 去重（按名称+峰位+卡片）
    def sig(s):
        return (nk(s.get("name") or ""), tuple(round(p["pos"], 3) for p in s.get("peaks") or []),
                code_digits(s.get("card")))
    dedup = {}
    for s in truth["samples"] + found:
        if not s.get("name") and not s.get("peaks"):
            continue
        sg = sig(s)
        if sg not in dedup or (len(s.get("peaks") or []) + len(s.get("curve") or []) >
                               len(dedup[sg].get("peaks") or []) + len(dedup[sg].get("curve") or [])):
            dedup[sg] = s
    samples = list(dedup.values())
    # 合并同名样本（不同出现处可能补充字段）
    merged = {}
    order = []
    for s in samples:
        key = nk(s.get("name") or "")
        if key in merged:
            m = merged[key]
            for f in ("color", "card", "curve", "xlim", "xticks", "panel"):
                if not m.get(f) and s.get(f):
                    m[f] = s[f]
            if len(s.get("peaks") or []) > len(m.get("peaks") or []):
                m["peaks"] = s["peaks"]
        else:
            merged[key] = s
            order.append(key)
    samples = [merged[k] for k in order]

    # ---------- 3) 卡片 ----------
    cards = []
    seen_codes = set()

    def add_card(c):
        if not c or not c.get("code"):
            return
        cd = code_digits(c["code"])
        if cd in seen_codes:
            # 合并峰位
            for old in cards:
                if code_digits(old["code"]) == cd and not old.get("peaks") and c.get("peaks"):
                    old["peaks"] = c["peaks"]
            return
        seen_codes.add(cd)
        cards.append(c)

    def scan_cards(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                kn = nk(k)
                if kn in ("cards", "pdfcards", "references", "standards", "jcpds", "standardcards",
                          "referencecards", "pdfcardsused", "cardlist"):
                    if isinstance(v, list):
                        for item in v:
                            add_card(norm_card(item))
                    elif isinstance(v, dict):
                        for kk, item in v.items():
                            if isinstance(item, dict):
                                add_card(norm_card(item, key=kk))
                            elif isinstance(item, (list, tuple)):
                                add_card({"code": norm_code(kk), "peaks": norm_peaks(item)})
                            elif isinstance(item, str):
                                add_card({"code": norm_code(item), "peaks": []})
                elif kn in ("pdf", "card", "standard", "reference", "referencecard", "standardcard") and isinstance(v, dict):
                    add_card(norm_card(v, key=k))
                elif isinstance(v, dict):
                    scan_cards(v)
                elif isinstance(v, list):
                    for item in v:
                        if isinstance(item, dict):
                            scan_cards(item)

    scan_cards(root)
    # 从样本的 card 字段补充
    for s in samples:
        if s.get("card"):
            add_card({"code": s["card"], "peaks": []})

    # ---------- 4) 面板 ----------
    panels_raw = None
    for k, v in root.items():
        if nk(k) in ("panels", "subplots", "axes", "charts", "figures", "xrdpanels") and isinstance(v, (list, tuple)):
            panels_raw = list(v)
            break

    def resolve_samples_for_panel(pentry, fallback_samples):
        refs = None
        if isinstance(pentry, dict):
            for k, v in pentry.items():
                if nk(k) in ("samples", "patterns", "traces", "curves", "series", "items", "data",
                             "xrd", "datasets", "entries") and isinstance(v, (list, tuple)):
                    refs = v
                    break
        if refs is None:
            return list(fallback_samples)
        out = []
        for ref in refs:
            if isinstance(ref, str):
                match = next((s for s in fallback_samples if nk(s.get("name")) == nk(ref)), None)
                out.append(match if match else norm_sample({"name": ref}, fallback_name=ref))
            elif isinstance(ref, dict):
                # 合并全局同名样本
                nm = get_first(ref, NAME_KEYS, want=("str",))[1]
                base = next((s for s in fallback_samples if nm and nk(s.get("name")) == nk(nm)), None)
                if base:
                    merged_ref = dict(base.get("raw") or {})
                    merged_ref.update(ref)
                    merged_ref.setdefault("name", base.get("name"))
                    out.append(norm_sample(merged_ref, fallback_name=nm))
                else:
                    out.append(norm_sample(ref))
        return [s for s in out if s.get("name") or s.get("peaks") or s.get("curve")]

    root_xlim = None
    root_xticks = None
    for k, v in root.items():
        if nk(k) in XLIM_KEYS and isinstance(v, (list, tuple)) and len(v) >= 2 and root_xlim is None:
            a, b = as_float(v[0]), as_float(v[1])
            if a is not None and b is not None:
                root_xlim = [a, b]
        if nk(k) in XTICKS_KEYS and isinstance(v, (list, tuple)) and root_xticks is None:
            if all(as_float(q) is not None for q in v):
                root_xticks = [as_float(q) for q in v]

    panels = []
    if panels_raw:
        for i, p in enumerate(panels_raw):
            if not isinstance(p, dict):
                continue
            pid = None
            ptitle = None
            for k, v in p.items():
                kn = nk(k)
                if kn in ("id", "panel", "panelid", "label", "name", "key") and isinstance(v, (str, int, float)) and pid is None:
                    pid = str(v)
                if kn in ("title", "panel_title", "heading", "caption") and isinstance(v, str):
                    ptitle = v
            xlim = None
            xticks = None
            for k, v in p.items():
                kn = nk(k)
                if kn in XLIM_KEYS and isinstance(v, (list, tuple)) and len(v) >= 2:
                    a, b = as_float(v[0]), as_float(v[1])
                    if a is not None and b is not None:
                        xlim = [a, b]
                if kn in XTICKS_KEYS and isinstance(v, (list, tuple)) and all(as_float(q) is not None for q in v):
                    xticks = [as_float(q) for q in v]
            ps = resolve_samples_for_panel(p, samples)
            if not ps:
                # 面板自身 dict 也可能是 sample（单样品面板）
                if looks_like_sample(p):
                    ps = [norm_sample(p)]
            panels.append({"index": i, "id": pid, "title": ptitle, "samples": ps,
                           "xlim": xlim or root_xlim, "xticks": xticks or root_xticks,
                           "raw": p})
    if not panels:
        # 按样本的 panel 字段分组
        groups = {}
        for s in samples:
            pv = s.get("panel")
            key = None
            if isinstance(pv, (int, float)):
                key = str(int(pv))
            elif isinstance(pv, str):
                key = pv.strip().lower()
            if key is not None:
                groups.setdefault(key, []).append(s)
        if len(groups) >= 2:
            def sort_key(k):
                return (0, int(k)) if k.isdigit() else (1, k)
            for i, key in enumerate(sorted(groups, key=sort_key)):
                panels.append({"index": i, "id": key, "title": None, "samples": groups[key],
                               "xlim": root_xlim, "xticks": root_xticks, "raw": {}})
        else:
            panels.append({"index": 0, "id": None, "title": None, "samples": samples,
                           "xlim": root_xlim, "xticks": root_xticks, "raw": {}})
    # 每个面板若没有样本但有全局样本 → ？
    if samples and all(not p["samples"] for p in panels):
        for p in panels:
            p["samples"] = list(samples)
    # 把面板属性回填到样本副本（xlim/xticks 供校准）
    for p in panels:
        for s in p["samples"]:
            if not s.get("xlim") and p.get("xlim"):
                s["xlim"] = p["xlim"]
            if not s.get("xticks") and p.get("xticks"):
                s["xticks"] = p["xticks"]

    truth["samples"] = samples
    truth["panels"] = panels
    truth["cards"] = cards
    truth["raw_keys"] = sorted(root.keys())
    return truth


def load_truth(path):
    with open(path, "r", encoding="utf-8-sig") as fh:
        data = json.load(fh)
    return extract_truth(data), data


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("data_json")
    a = ap.parse_args()
    truth, raw = load_truth(a.data_json)
    print(json.dumps({k: truth[k] for k in ("samples", "panels", "cards", "raw_keys")}, ensure_ascii=False, indent=2)[:6000])
