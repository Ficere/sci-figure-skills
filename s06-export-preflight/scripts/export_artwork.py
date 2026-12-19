#!/usr/bin/env python3
"""按技术要求导出科研图稿并做真实文件预检。

用法（题目约定）:
    python3 export_artwork.py <要求.json> <作图脚本.py> <输出目录>

产物:
    <输出目录>/<file_name>      导出的 TIFF / PDF / EPS
    <输出目录>/preflight.json    required / measured / pass + all_pass
    <输出目录>/result.json       平台统一约定（含 case_id 与 output_contract 字段）

设计要点:
  * 作图脚本只需提供 make_figure() -> matplotlib.figure.Figure；不修改其科学内容。
  * 尺寸/分辨率/颜色/压缩/字体/透明度/线宽/大小上限全部从要求 JSON 容错读取。
  * 缺 Pillow 时 TIFF 走纯标准库写出；缺 matplotlib 时如实失败并仍写出 result.json。
  * preflight 的 measured 来自对磁盘文件的回读与对真实 Figure 的渲染器测量。
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile
import warnings
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import preflight  # noqa: E402
import spec_utils  # noqa: E402
import tiff_io  # noqa: E402
from spec_utils import Spec, as_dpi, as_length_mm, load_json  # noqa: E402


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def note(msg):
    print(f"[export] {msg}", file=sys.stderr)


# ==========================================================================
# 1. 归一化要求 JSON
# ==========================================================================
_PAIR_KEYS = ["figure_size", "physical_size", "size_mm", "size_cm", "size_in", "size_inches",
              "dimensions", "output_size", "page_size", "canvas_size", "figure_dimensions",
              "target_size", "image_size", "artwork_size", "figure_size_mm", "figure_size_in",
              "figsize", "fig_size", "figsize_in", "figure_inches", "target_figsize"]


def _container_for(spec_data, names):
    """在嵌套数据中查找值为 list/dict 的容器键。返回 (value, path, key)。"""
    wanted = {spec_utils._norm(n) for n in names}
    found = []

    def walk(obj, prefix):
        if isinstance(obj, dict):
            for k, v in obj.items():
                p = f"{prefix}.{k}" if prefix else str(k)
                kn = spec_utils._norm(k)
                if kn in wanted and isinstance(v, (list, tuple, dict)):
                    found.append((v, p, k))
                walk(v, p)
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                walk(v, f"{prefix}[{i}]")

    walk(spec_data, "")
    return found[0] if found else (None, None, None)


def resolve_requirements(data, spec_path: str = ""):
    """返回 (requirements, figure_script_hint)。requirements 的键为规范名。"""
    s = Spec(data, spec_path)
    req = {}
    unmapped = []

    def take(key, names, default=None):
        v, p = s.find(names)
        if v is None:
            return default
        return v

    file_name = take("file_name", ["file_name", "filename", "output_file", "target_file",
                                   "output_filename", "target_filename", "output_name", "file"])
    if isinstance(file_name, list):
        file_name = file_name[0] if file_name else None
    fmt = take("format", ["format", "target_format", "file_format", "output_format",
                          "file_type", "export_format", "target_type", "type"])
    if fmt is None and file_name:
        fmt = Path(str(file_name)).suffix.lstrip(".")
    fmt = preflight.norm_format(fmt if fmt is not None else "png")
    if file_name:
        file_name = Path(str(file_name).strip()).name
        if "." not in file_name:
            ext = {"tiff": ".tiff", "pdf": ".pdf", "eps": ".eps"}.get(fmt, "")
            if ext:
                file_name += ext

    dpi = as_dpi(take("dpi", ["dpi", "resolution_dpi", "target_dpi", "output_dpi",
                              "resolution", "ppi", "dpi_value", "pixel_density"]))
    req["dpi_required"] = dpi is not None

    # ---- 尺寸 ----
    unit = take("unit", ["unit", "size_unit", "dimension_unit", "length_unit", "units"])
    if isinstance(unit, dict):
        unit = None
    width_v = take("width", ["width_mm", "figure_width_mm", "physical_width_mm", "size_width_mm",
                             "image_width_mm", "width_cm", "figure_width_cm", "width_in",
                             "figure_width_in", "width_inches", "figure_width_inches",
                             "width_inch", "figure_width_inch", "fig_width", "fig_width_in",
                             "figure_width", "physical_width"])
    height_v = take("height", ["height_mm", "figure_height_mm", "physical_height_mm",
                               "size_height_mm", "image_height_mm", "height_cm",
                               "figure_height_cm", "height_in", "figure_height_in",
                               "height_inches", "figure_height_inches",
                               "figure_height", "physical_height"])
    width_key = s.find(["width_mm", "figure_width_mm", "physical_width_mm", "size_width_mm",
                        "width_cm", "figure_width_cm", "width_in", "figure_width_in",
                        "width_inches", "figure_width_inches", "width_inch", "figure_width_inch",
                        "fig_width", "fig_width_in", "figure_width", "physical_width"])[1] or ""
    height_key = s.find(["height_mm", "figure_height_mm", "physical_height_mm",
                         "size_height_mm", "height_cm", "figure_height_cm", "height_in",
                         "figure_height_in", "height_inches", "figure_height_inches",
                         "height_inch", "figure_height_inch", "fig_height", "fig_height_in",
                         "figure_height", "physical_height"])[1] or ""
    if width_v is None or height_v is None:
        pair, ppath, pkey = _container_for(data, _PAIR_KEYS)
        if pair is not None:
            if isinstance(pair, dict):
                sub = Spec(pair)
                if width_v is None:
                    width_v = sub.find(["width", "w", "x"])[0]
                    width_key = "width"
                if height_v is None:
                    height_v = sub.find(["height", "h", "y"])[0]
                    height_key = "height"
                if unit is None:
                    unit = sub.find(["unit", "units"])[0]
            elif isinstance(pair, (list, tuple)) and len(pair) >= 2:
                if width_v is None:
                    width_v = pair[0]
                    width_key = pkey
                if height_v is None:
                    height_v = pair[1]
                    height_key = pkey
            if unit is None and pkey:
                pk = spec_utils._norm(pkey)
                if pk.endswith("mm"):
                    unit = "mm"
                elif pk.endswith("cm"):
                    unit = "cm"
                elif pk.endswith("in") or pk.endswith("inches"):
                    unit = "in"
    def _with_unit(v, key):
        if v is None:
            return None
        if isinstance(v, str) and re.search(r"[a-zA-Zµμ]", v):
            return as_length_mm(v, key, dpi)
        if unit:
            return as_length_mm(f"{v} {unit}", key, dpi)
        return as_length_mm(v, key, dpi)
    width_mm = _with_unit(width_v, width_key)
    height_mm = _with_unit(height_v, height_key)
    req["width_mm"] = round(width_mm, 4) if width_mm else None
    req["height_mm"] = round(height_mm, 4) if height_mm else None
    req["width_source"] = width_key or None
    req["height_source"] = height_key or None

    # ---- 颜色 / 压缩 ----
    req["color_mode"] = preflight.norm_color(take("color_mode", [
        "color_mode", "colour_mode", "colorspace", "color_space", "colour_space",
        "color", "colour", "image_mode", "color_type", "channel_mode", "color_model"]))
    req["compression"] = preflight.norm_compression(take("compression", [
        "compression", "tiff_compression", "compress", "compression_type",
        "compression_method", "image_compression", "codec"]))

    # ---- 字体 ----
    font_v = take("font", ["font", "font_family", "font_name", "required_font",
                           "font_families", "fonts", "typeface", "family"])
    font_dict = font_v if isinstance(font_v, dict) else None
    if isinstance(font_v, str):
        font_v = [x.strip() for x in re.split(r"[,;/，、]", font_v) if x.strip()]
    elif isinstance(font_v, (list, tuple)):
        font_v = [str(x) for x in font_v if str(x).strip()]
    elif isinstance(font_v, dict):
        font_v = [str(font_v.get("family") or font_v.get("name") or "")] if (font_v.get("family") or font_v.get("name")) else None
    req["font"] = font_v
    fv, fp = s.find(["embed_font", "embed_fonts", "font_embedded", "font_embedding",
                     "font_embed", "embedding", "subset_fonts", "font_subset"])
    if fv is None:
        fv, fp = s.find(["embedded_font", "embed"])
    if fv is None and font_dict is not None:
        for k in ("embed", "embedded", "embed_font", "font_embed", "embed_fonts", "required"):
            if k in font_dict:
                fv = font_dict[k]
                break
    req["font_embed"] = fv
    if fp:
        s.used.add(fp)

    # ---- 透明度 / 背景 ----
    tv = take("transparent", ["transparent", "transparency", "transparent_background",
                              "background_transparent", "transparent_bg", "alpha_background"])
    bg = take("background", ["background_color", "bg_color", "background", "facecolor",
                             "figure_facecolor", "bg"])
    if isinstance(bg, str) and bg.strip().lower() in ("transparent", "none", "no", "null"):
        if tv is None:
            tv = True
        bg = None
    elif isinstance(bg, str) and bg.strip().lower() in ("white", "#ffffff", "#fff", "白色"):
        if tv is None:
            tv = False
    req["transparent"] = tv
    req["background"] = bg if isinstance(bg, str) and bg.strip().lower() not in ("transparent", "none") else None

    # ---- 线宽 / 字号 ----
    req["line_width_pt"] = as_dpi(take("line_width", ["line_width_pt", "line_width", "linewidth",
                                                     "line_width_pt_all", "stroke_width",
                                                     "all_line_width_pt"]))
    req["min_line_width_pt"] = as_dpi(take("min_line_width", [
        "min_line_width_pt", "min_line_width", "min_linewidth", "line_width_min",
        "minimum_line_width", "min_stroke_width", "min_line_width_mm", "min_width_pt",
        "min_width", "minimum_linewidth", "line_width_min_pt"]))
    # 单位若是 mm 则换算为 pt
    mlw_key = s.find(["min_line_width_pt", "min_line_width", "min_linewidth", "line_width_min",
                      "minimum_line_width", "min_stroke_width", "min_line_width_mm",
                      "min_width_pt", "min_width", "minimum_linewidth", "line_width_min_pt"])[1] or ""
    if req["min_line_width_pt"] is not None and ("mm" in mlw_key or "inch" in mlw_key):
        req["min_line_width_pt"] = req["min_line_width_pt"] * 72.0 / 25.4
    req["min_font_size_pt"] = as_dpi(take("min_font_size", [
        "min_font_size_pt", "min_font_size", "min_fontsize", "minimum_font_size",
        "font_size_min", "min_text_size_pt", "min_size", "minimum_size"]))
    if req["min_font_size_pt"] is None and font_dict is not None:
        for k in ("min_size", "minimum_size", "min", "min_font_size"):
            if k in font_dict:
                req["min_font_size_pt"] = as_dpi(font_dict[k])
                break

    # ---- 文件大小上限 ----
    size_v = None
    size_key = ""
    for k in ["max_file_size_bytes", "max_bytes", "file_size_limit_bytes", "max_file_size_kb",
              "max_size_kb", "file_size_limit_kb", "size_limit_kb", "max_file_size_mb",
              "max_size_mb", "file_size_limit_mb", "max_file_size", "file_size_limit",
              "size_limit", "max_size"]:
        v, p = s.find([k])
        if v is not None:
            size_v, size_key = v, p or k
            break
    if size_v is not None:
        n = as_dpi(size_v)
        if n is not None:
            k = spec_utils._norm(size_key)
            if "bytes" in k:
                mult = 1
            elif "kb" in k or "kib" in k:
                mult = 1024
            elif "mb" in k or "mib" in k:
                mult = 1024 * 1024
            else:
                sval = str(size_v).lower()
                if "mb" in sval:
                    mult = 1024 * 1024
                elif "kb" in sval:
                    mult = 1024
                elif "gb" in sval:
                    mult = 1024 ** 3
                elif n >= 1_000_000:
                    mult = 1
                else:
                    mult = 1024
            req["max_file_size_bytes"] = int(n * mult)

    # ---- 矢量保留 ----
    kv = take("keep_vector", ["keep_vector", "preserve_vector", "vector_output", "retain_vector",
                              "vector", "vector_only"])
    if kv is not None:
        if isinstance(kv, str):
            kv = kv.strip().lower() in ("true", "yes", "1", "vector", "keep", "保留", "是", "需要")
        req["keep_vector"] = bool(kv)

    # ---- 容差 / 案例号 ----
    tol = as_dpi(take("size_tol", ["size_tolerance_mm", "size_tolerance", "tolerance_mm",
                                   "dimension_tolerance_mm"]))
    if tol is not None:
        req["size_tolerance_mm"] = tol
    cid = take("case_id", ["case_id", "task_id", "instance_id", "challenge_id", "sample_id"])
    if cid is not None:
        req["case_id"] = str(cid)

    # ---- 未识别的键（只记录，不臆测） ----
    for path, _value in s.flat:
        norm_leaf = spec_utils._norm(path.split(".")[-1])
        if not norm_leaf:
            continue
        if path in s.used:
            continue
        if norm_leaf in ("description", "notes", "note", "comment", "comments", "schema",
                         "schema_version", "version", "title", "name", "instruction",
                         "instructions", "requirements", "spec", "specification"):
            continue
        unmapped.append(path)
    req["unmapped_keys"] = sorted(set(unmapped))
    req["requirements_source"] = spec_path
    req["file_name"] = file_name
    req["format"] = fmt
    req["dpi"] = dpi
    return req


# ==========================================================================
# 2. 加载作图脚本并取得 Figure
# ==========================================================================
def _load_script(script_path: Path):
    import matplotlib
    matplotlib.use("Agg", force=True)
    import matplotlib.pyplot as plt  # noqa: F401
    spec_mod = importlib.util.spec_from_file_location(
        "provided_figure_" + hashlib.sha1(str(script_path).encode()).hexdigest()[:10], str(script_path))
    module = importlib.util.module_from_spec(spec_mod)
    sys.modules[spec_mod.name] = module
    old_cwd = os.getcwd()
    sys.path.insert(0, str(script_path.parent))
    try:
        os.chdir(script_path.parent)
        spec_mod.loader.exec_module(module)
    finally:
        os.chdir(old_cwd)
    return module


def _find_figure(module, spec_data):
    from matplotlib.figure import Figure
    fn = getattr(module, "make_figure", None)
    if callable(fn):
        try:
            import inspect
            sig = inspect.signature(fn)
            positional = [p for p in sig.parameters.values()
                          if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD) and p.default is p.empty]
            if len(positional) == 0:
                fig = fn()
            else:
                fig = fn(spec_data)
        except TypeError:
            fig = fn(spec_data)
        fig = _coerce_figure(fig)
        if fig is not None:
            return fig, "make_figure"
    # 扫描模块里的 Figure 实例
    for attr in dir(module):
        try:
            value = getattr(module, attr)
        except Exception:
            continue
        if isinstance(value, Figure):
            if len(value.axes) or len(value.texts) or len(value.images):
                return value, f"module.{attr}"
    # 兜底：以 __main__ 方式执行脚本（抑制 show），再从 pyplot 取图
    try:
        import matplotlib.pyplot as plt
        import runpy
        old_show = plt.show
        plt.show = lambda *a, **k: None
        old_cwd = os.getcwd()
        try:
            os.chdir(Path(module.__file__).resolve().parent)
            runpy.run_path(str(Path(module.__file__).resolve()), run_name="__main__")
        finally:
            os.chdir(old_cwd)
            plt.show = old_show
        nums = plt.get_fignums()
        if nums:
            return plt.figure(nums[-1]), "runpy(__main__)"
    except Exception as exc:
        note(f"fallback runpy failed: {exc}")
    return None, None


def _coerce_figure(obj):
    from matplotlib.figure import Figure
    if isinstance(obj, Figure):
        return obj
    if isinstance(obj, (list, tuple)) and obj:
        return _coerce_figure(obj[0])
    if hasattr(obj, "figure") and isinstance(getattr(obj, "figure"), Figure):
        return obj.figure
    if hasattr(obj, "get_figure"):
        try:
            f = obj.get_figure()
            if isinstance(f, Figure):
                return f
        except Exception:
            pass
    return None


# ==========================================================================
# 3. 样式/布局清理
# ==========================================================================
def _resolve_fonts(requested):
    from matplotlib import font_manager
    available = {}
    for entry in font_manager.fontManager.ttflist:
        available.setdefault(entry.name.lower(), entry.name)
    chosen, missing = [], []
    for name in requested or []:
        key = str(name).strip().lower()
        if key in available:
            chosen.append(available[key])
        else:
            # 常见别名
            alias = {"arial": ["liberation sans", "dejavu sans"],
                     "helvetica": ["arial", "liberation sans", "dejavu sans"],
                     "times": ["times new roman", "liberation serif", "dejavu serif"],
                     "times new roman": ["liberation serif", "dejavu serif"],
                     "simsun": ["songti sc", "stsong", "noto serif cjk sc", "arial unicode ms"],
                     "songti": ["songti sc", "stsong", "arial unicode ms"],
                     "simhei": ["heiti sc", "stheiti", "arial unicode ms"],
                     "microsoft yahei": ["pingfang sc", "heiti sc", "arial unicode ms"],
                     "arial unicode ms": ["arial unicode"],
                     "宋体": ["songti sc", "stsong", "noto serif cjk sc", "source han serif sc", "arial unicode ms"],
                     "仿宋": ["fangsong", "stfangso", "songti sc", "stsong"],
                     "黑体": ["heiti sc", "stheiti", "pingfang sc", "noto sans cjk sc", "source han sans sc"],
                     "楷体": ["kaiti sc", "stkaiti", "songti sc"],
                     "微软雅黑": ["microsoft yahei", "pingfang sc", "heiti sc", "noto sans cjk sc"],
                     "等线": ["dengxian", "pingfang sc", "heiti sc"],
                     "思源宋体": ["noto serif cjk sc", "source han serif sc", "songti sc"],
                     "思源黑体": ["noto sans cjk sc", "source han sans sc", "heiti sc"]}.get(key, [])
            hit = next((available[a] for a in alias if a in available), None)
            if hit:
                chosen.append(hit)
            else:
                missing.append(str(name))
    return chosen, missing


_CJK_FALLBACK = ["Arial Unicode MS", "PingFang SC", "Songti SC", "STSong", "Heiti SC", "STHeiti",
                 "Hiragino Sans GB", "Noto Sans CJK SC", "Noto Serif CJK SC", "Source Han Sans SC",
                 "Source Han Serif SC", "Microsoft YaHei", "SimSun", "SimHei", "WenQuanYi Zen Hei",
                 "WenQuanYi Micro Hei", "Droid Sans Fallback", "DejaVu Sans"]


def _configure_matplotlib(req, env_notes):
    import matplotlib
    from matplotlib import rcParams
    from matplotlib import font_manager
    chosen, missing = _resolve_fonts(req.get("font"))
    available = set()
    normal_available = set()
    for entry in font_manager.fontManager.ttflist:
        available.add(entry.name)
        if str(entry.weight).lower() in ("normal", "medium", "regular", "400", "book"):
            normal_available.add(entry.name)
    cjk = [f for f in _CJK_FALLBACK if f in normal_available]
    if (not cjk) and available:
        cjk = [f for f in _CJK_FALLBACK if f in available][:2]
    base = (chosen or []) + (["DejaVu Sans"] if "DejaVu Sans" in available else [])
    # 字体回退链：要求的字体在前，CJK 字体随后，DejaVu 兜底
    chain = []
    for f in base + cjk:
        if f not in chain:
            chain.append(f)
    if chain:
        rcParams["font.family"] = chain
        rcParams["font.sans-serif"] = chain
        rcParams["font.serif"] = chain
    env_notes["cjk_fallbacks"] = cjk
    try:
        import logging
        logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
    except Exception:
        pass
    rcParams["pdf.fonttype"] = 42 if (req.get("font_embed") not in (False, "false", "none") or req.get("font")) else 42
    rcParams["ps.fonttype"] = 42
    rcParams["ps.useafm"] = False
    rcParams["ps.usedistiller"] = False
    rcParams["pdf.use14corefonts"] = False
    rcParams["svg.fonttype"] = "none"
    rcParams["axes.unicode_minus"] = False
    env_notes["requested_fonts"] = req.get("font")
    env_notes["resolved_fonts"] = chosen
    env_notes["missing_fonts"] = missing
    return chosen, missing



_CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
_SUP = str.maketrans("0123456789+-=()n", "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079\u207a\u207b\u207c\u207d\u207e\u207f")
_SUB = str.maketrans("0123456789+-=()", "\u2080\u2081\u2082\u2083\u2084\u2085\u2086\u2087\u2088\u2089\u208a\u208b\u208c\u208d\u208e")
_SUP_OK = set("0123456789+-=()n")
_SUB_OK = set("0123456789+-=()")


def _latex_segment_to_unicode(seg: str):
    """把简单 LaTeX 片段转成 Unicode；遇到不认识的命令返回 None（不改写）。"""
    s = seg
    for a, b in (("\\,", " "), ("\\;", " "), ("\\!", ""), ("\\ ", " "), ("\\%", "%"),
                 ("\\times", "\u00d7"), ("\\cdot", "\u00b7"), ("\\mu", "\u03bc"),
                 ("\\alpha", "\u03b1"), ("\\beta", "\u03b2"), ("\\gamma", "\u03b3"),
                 ("\\delta", "\u03b4"), ("\\theta", "\u03b8"), ("\\lambda", "\u03bb"),
                 ("\\circ", "\u00b0"), ("\\degree", "\u00b0"), ("\\Omega", "\u03a9"),
                 ("\\omega", "\u03c9"), ("\\pm", "\u00b1"), ("\\approx", "\u2248"),
                 ("\\sim", "~"), ("\\le", "\u2264"), ("\\ge", "\u2265"), ("\\textdegree", "\u00b0")):
        s = s.replace(a, b)
    for _ in range(4):
        new = re.sub(r"\\(?:mathrm|text|mathbf|mathit|mathsf|mathtt|rm|it|bf|sf|tt|operatorname)\{([^{}]*)\}", r"\1", s)
        if new == s:
            break
        s = new
    def sup(m):
        inner = m.group(1) if m.group(1) is not None else m.group(2)
        if inner and all(ch in _SUP_OK for ch in inner):
            return inner.translate(_SUP)
        if inner in ("o", "\u2218", "0"):
            return "\u00b0"
        if inner in ("\u2218\u2218",):
            return "\u00b0\u00b0"
        return None

    def sub(m):
        inner = m.group(1) if m.group(1) is not None else m.group(2)
        if inner and all(ch in _SUB_OK for ch in inner):
            return inner.translate(_SUB)
        return None

    s2 = re.sub(r"\^\{([^{}]*)\}|\^(.)", lambda m: (sup(m) if sup(m) is not None else m.group(0)), s)
    if "^" in s2:
        return None
    s3 = re.sub(r"_\{([^{}]*)\}|_(.)", lambda m: (sub(m) if sub(m) is not None else m.group(0)), s2)
    if "_" in s3:
        return None
    if "{" in s3 or "}" in s3:
        return None
    if "$" in s3 or "\\" in s3:
        return None
    return s3


def _normalize_mixed_text(fig):
    """含 CJK 且含 $...$ 的文本：mathtext 不支持 CJK 回退，把简单 LaTeX 转 Unicode。"""
    from matplotlib.text import Text
    rewrites = []
    for t in fig.findobj(Text):
        try:
            raw = t.get_text()
            if not raw or "$" not in raw or not _CJK_RE.search(raw):
                continue
            parts = raw.split("$")
            if len(parts) % 2 == 0:  # 不闭合的 $，不动
                continue
            out = []
            ok = True
            for i, part in enumerate(parts):
                if i % 2 == 0:
                    out.append(part)
                else:
                    conv = _latex_segment_to_unicode(part)
                    if conv is None:
                        ok = False
                        break
                    out.append(conv)
            if ok:
                new = "".join(out)
                if new != raw:
                    t.set_text(new)
                    rewrites.append({"before": raw[:80], "after": new[:80]})
        except Exception:
            continue
    return rewrites


def _apply_layout_and_style(fig, req, dpi, env_notes):
    import matplotlib
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    from matplotlib.text import Text
    from matplotlib.collections import Collection
    from matplotlib.figure import Figure

    # ---- 物理尺寸 ----
    cur_w, cur_h = fig.get_size_inches()
    w_in = req["width_mm"] / 25.4 if req.get("width_mm") else None
    h_in = req["height_mm"] / 25.4 if req.get("height_mm") else None
    if w_in and h_in:
        fig.set_size_inches(w_in, h_in)
    elif w_in:
        fig.set_size_inches(w_in, cur_h * w_in / cur_w if cur_w else cur_h)
    elif h_in:
        fig.set_size_inches(cur_w * h_in / cur_h if cur_h else cur_w, h_in)
    env_notes["size_in_inches"] = [round(x, 4) for x in fig.get_size_inches()]

    # ---- 线宽 ----
    lw_exact = req.get("line_width_pt")
    lw_min = req.get("min_line_width_pt")
    changed_lines = 0
    if lw_exact is not None or lw_min is not None:
        for obj in fig.findobj():
            try:
                if not obj.get_visible():
                    continue
            except Exception:
                pass
            if isinstance(obj, Line2D):
                try:
                    cur = float(obj.get_linewidth())
                except Exception:
                    continue
                if cur <= 0:
                    cur = 1.0
                new = cur
                if lw_exact is not None:
                    new = float(lw_exact)
                elif lw_min is not None:
                    new = max(cur, float(lw_min))
                if abs(new - cur) > 1e-9:
                    try:
                        obj.set_linewidth(new)
                        changed_lines += 1
                    except Exception:
                        pass
            elif isinstance(obj, Patch):
                try:
                    cur = float(obj.get_linewidth())
                except Exception:
                    continue
                if cur <= 0:
                    continue
                new = cur
                if lw_exact is not None:
                    new = float(lw_exact)
                elif lw_min is not None:
                    new = max(cur, float(lw_min))
                if abs(new - cur) > 1e-9:
                    try:
                        obj.set_linewidth(new)
                        changed_lines += 1
                    except Exception:
                        pass
            elif isinstance(obj, Collection):
                try:
                    lws = list(obj.get_linewidths())
                except Exception:
                    continue
                if not lws:
                    continue
                new_lws = []
                changed = False
                for cur in lws:
                    cur = float(cur)
                    new = cur
                    if lw_exact is not None:
                        new = float(lw_exact)
                    elif lw_min is not None:
                        new = max(cur, float(lw_min))
                    if abs(new - cur) > 1e-9:
                        changed = True
                    new_lws.append(new)
                if changed:
                    try:
                        obj.set_linewidth(new_lws)
                        changed_lines += 1
                    except Exception:
                        pass
    env_notes["line_artists_changed"] = changed_lines

    # ---- 最小字号 ----
    fs_min = req.get("min_font_size_pt")
    changed_texts = 0
    if fs_min is not None:
        for obj in fig.findobj(Text):
            try:
                if not obj.get_visible():
                    continue
                cur = float(obj.get_fontsize())
                if cur > 0 and cur < fs_min - 1e-6 and obj.get_text().strip():
                    obj.set_fontsize(float(fs_min))
                    changed_texts += 1
            except Exception:
                continue
    env_notes["text_size_changed"] = changed_texts
    return fig


def _out_of_view_tick_ids(fig):
    """数据范围之外的 tick 文本不会被真正绘制，测量时必须排除。"""
    bad = set()
    for ax in getattr(fig, "axes", []):
        for aname in ("xaxis", "yaxis"):
            try:
                axis = getattr(ax, aname)
                lim = ax.get_xlim() if aname == "xaxis" else ax.get_ylim()
                lo, hi = sorted(lim)
                ticks = list(axis.get_major_ticks()) + list(axis.get_minor_ticks())
                for tick in ticks:
                    try:
                        loc = tick.get_loc()
                    except Exception:
                        continue
                    if loc is None:
                        continue
                    if loc < lo - 1e-9 or loc > hi + 1e-9:
                        for lab in (tick.label1, tick.label2):
                            bad.add(id(lab))
            except Exception:
                continue
    return bad


def _collect_texts(fig):
    from matplotlib.text import Text
    bad = _out_of_view_tick_ids(fig)
    out = []
    for obj in fig.findobj(Text):
        try:
            if not obj.get_visible():
                continue
            if id(obj) in bad:
                continue
            if not obj.get_text().strip():
                continue
            # 跳过不在任何可见 axes/figure 上的文本
            out.append(obj)
        except Exception:
            continue
    return out


def _visible_axes_check(text, fig):
    try:
        ax = getattr(text, "axes", None)
        if ax is not None and not ax.get_visible():
            return False
    except Exception:
        pass
    return True


def measure_figure(fig, dpi, env, capture_warnings=True):
    """在导出 dpi 下真实渲染，测量字体/线宽/裁切/缺字。"""
    from matplotlib.text import Text
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    from matplotlib.collections import Collection
    from matplotlib.image import AxesImage
    from matplotlib import font_manager

    fig.set_dpi(dpi)
    metrics = {"warnings": [], "clipped_texts": [], "missing_glyphs": [],
               "layout_repairs": [], "n_texts": 0, "n_lines": 0, "n_patches": 0,
               "figure_images": 0}
    caplist = []
    log_msgs = []
    import logging as _logging

    class _GlyphLogHandler(_logging.Handler):
        def emit(self, record):
            try:
                msg = record.getMessage()
                if "glyph" in msg.lower():
                    log_msgs.append(msg)
            except Exception:
                pass

    log_handler = _GlyphLogHandler()
    mlog = _logging.getLogger("matplotlib")
    old_level = mlog.level
    ctx = warnings.catch_warnings(record=True) if capture_warnings else None
    if ctx is not None:
        ctx.__enter__()
        warnings.simplefilter("always")
    try:
        if capture_warnings:
            mlog.addHandler(log_handler)
            if old_level > _logging.WARNING or old_level == _logging.NOTSET:
                mlog.setLevel(_logging.WARNING)
        fig.canvas.draw()
    finally:
        if ctx is not None:
            caplist = list(ctx.__exit__(None, None, None) or [])
        if capture_warnings:
            mlog.removeHandler(log_handler)
            mlog.setLevel(old_level)
    renderer = fig.canvas.get_renderer()
    W, H = fig.canvas.get_width_height()
    metrics["canvas_px"] = [int(W), int(H)]

    # 缺字
    miss = []
    for msg in [str(w.message) for w in caplist] + list(log_msgs):
        ml = msg.lower()
        if ("glyph" in ml and ("missing" in ml or "does not have a glyph" in ml or "dummy symbol" in ml)):
            if msg not in miss:
                miss.append(msg)
    metrics["missing_glyphs"] = miss[:50]

    # 字体/字号/裁切
    fam_cache = {}
    families, sizes, clipped = set(), [], []
    for t in _collect_texts(fig):
        if not _visible_axes_check(t, fig):
            continue
        try:
            sizes.append(round(float(t.get_fontsize()), 2))
        except Exception:
            pass
        try:
            fp = t.get_fontpath() if hasattr(t, "get_fontpath") else None
            if fp:
                path = fp
            else:
                path = font_manager.findfont(t.get_fontproperties(), fallback_to_default=True)
            if path not in fam_cache:
                fam_cache[path] = font_manager.FontProperties(fname=path).get_name()
            families.add(fam_cache[path])
        except Exception:
            try:
                families.add(str(t.get_fontfamily()[0]))
            except Exception:
                pass
        try:
            bb = t.get_window_extent(renderer)
            tol = 1.0
            if bb.x0 < -tol or bb.y0 < -tol or bb.x1 > W + tol or bb.y1 > H + tol:
                clipped.append({"text": t.get_text()[:60],
                                "bbox": [round(bb.x0, 2), round(bb.y0, 2), round(bb.x1, 2), round(bb.y1, 2)],
                                "canvas": [int(W), int(H)]})
        except Exception:
            pass
    metrics["font_families"] = sorted(families)
    metrics["font_sizes_pt"] = sorted(set(sizes))
    metrics["n_texts"] = len(sizes)
    metrics["clipped_texts"] = clipped

    # 线宽
    widths = []
    n_lines = n_patches = 0
    for obj in fig.findobj():
        try:
            if not obj.get_visible():
                continue
        except Exception:
            pass
        if isinstance(obj, Line2D):
            n_lines += 1
            try:
                lw = float(obj.get_linewidth())
                if lw > 0:
                    widths.append(round(lw, 4))
            except Exception:
                pass
        elif isinstance(obj, Patch):
            n_patches += 1
            try:
                lw = float(obj.get_linewidth())
                if lw > 0:
                    widths.append(round(lw, 4))
            except Exception:
                pass
        elif isinstance(obj, Collection):
            try:
                for lw in obj.get_linewidths():
                    lw = float(lw)
                    if lw > 0:
                        widths.append(round(lw, 4))
            except Exception:
                pass
    metrics["line_widths_pt"] = sorted(set(widths))
    metrics["min_line_width_pt"] = min(widths) if widths else None
    metrics["n_lines"] = n_lines
    metrics["n_patches"] = n_patches

    # 内嵌位图
    images = 0
    for obj in fig.findobj(AxesImage):
        try:
            if obj.get_visible() and (obj.get_array() is not None):
                images += 1
        except Exception:
            pass
    metrics["figure_images"] = images
    metrics["font_families_requested"] = env.get("requested_fonts")
    try:
        metrics["size_inches"] = [round(float(x), 4) for x in fig.get_size_inches()]
        metrics["dpi"] = float(fig.dpi)
    except Exception:
        pass
    return metrics


def _repair_layout(fig, req, dpi, env_notes, metrics):
    """若文字被裁：先 tight_layout（仅当无布局引擎），再逐次缩小越界文字字号。"""
    import matplotlib
    from matplotlib.text import Text

    repairs = []
    if not metrics.get("clipped_texts"):
        return metrics
    # 1) tight_layout
    try:
        engine = fig.get_layout_engine() if hasattr(fig, "get_layout_engine") else None
        engine_name = type(engine).__name__ if engine is not None else "None"
        if engine_name in ("PlaceHolderLayoutEngine", "None", "NoneType") and fig.axes:
            fig.tight_layout(pad=0.25)
            repairs.append("tight_layout(pad=0.25)")
            metrics = measure_figure(fig, dpi, env_notes)
    except Exception as exc:
        repairs.append(f"tight_layout failed: {exc}")
    # 2) 缩小越界文字
    for iteration in range(3):
        clipped = metrics.get("clipped_texts") or []
        if not clipped:
            break
        changed = 0
        for t in _collect_texts(fig):
            try:
                bb = t.get_window_extent(fig.canvas.get_renderer())
            except Exception:
                continue
            W, H = fig.canvas.get_width_height()
            if bb.x0 < -1.0 or bb.y0 < -1.0 or bb.x1 > W + 1.0 or bb.y1 > H + 1.0:
                cur = float(t.get_fontsize())
                new = max(4.0, round(cur * 0.85, 2))
                if new < cur:
                    try:
                        t.set_fontsize(new)
                        changed += 1
                    except Exception:
                        pass
        repairs.append(f"shrink_clipped_text r{iteration + 1}: {changed} text(s)")
        if not changed:
            break
        metrics = measure_figure(fig, dpi, env_notes)
    metrics["layout_repairs"] = repairs
    return metrics


# ==========================================================================
# 4. 导出
# ==========================================================================
def _export_tiff(fig, path: Path, req, dpi, transparent, facecolor, env_notes):
    tmp_png = path.parent / ("._tmp_" + path.stem + ".png")
    fig.savefig(tmp_png, format="png", dpi=dpi, transparent=transparent, facecolor=facecolor)
    color = preflight.norm_color(req.get("color_mode")) or "RGB"
    comp = preflight.norm_compression(req.get("compression")) or "none"
    try:
        from PIL import Image  # type: ignore
        src = Image.open(tmp_png)
        src.load()
        if transparent and color in ("RGB", "L"):
            color = "RGBA" if color == "RGB" else "LA"
            env_notes.setdefault("notes", []).append(
                f"transparent=true 且 color_mode={req.get('color_mode')}：输出带 alpha 的 {color} 以保留透明度")
        if color == "L":
            im = src.convert("L")
        elif color == "LA":
            im = src.convert("LA")
        elif color == "RGBA":
            im = src.convert("RGBA")
        elif color == "CMYK":
            im = src.convert("RGB").convert("CMYK")
        elif color == "1":
            im = src.convert("1")
        else:
            im = src.convert("RGB")
        if not transparent and color == "RGBA":
            # 显式要求 RGBA 时保留 alpha 通道（不透明）
            pass
        pil_comp = {"none": "raw", "lzw": "tiff_lzw", "deflate": "tiff_adobe_deflate",
                    "packbits": "packbits", "jpeg": "jpeg"}.get(comp, "raw")
        save_kwargs = {"format": "TIFF", "compression": pil_comp, "dpi": (dpi, dpi)}
        if comp == "jpeg" and im.mode not in ("RGB", "L", "CMYK"):
            im = im.convert("RGB")
        try:
            im.save(path, **save_kwargs)
        except Exception:
            save_kwargs["compression"] = "tiff_adobe_deflate"
            im.save(path, **save_kwargs)
        env_notes["tiff_writer"] = "Pillow"
        env_notes["actual_color_mode"] = im.mode
    except ImportError:
        # ---- 纯标准库降级 ----
        w, h, ch, px = tiff_io.decode_png(tmp_png.read_bytes())
        samples = ch
        photometric = None
        extra_alpha = False
        if color == "L":
            px = tiff_io.to_gray8(px, ch); samples = 1; photometric = 1
        elif color == "LA":
            px = tiff_io.to_la8(px, ch); samples = 2; photometric = 1; extra_alpha = True
        elif color == "RGB":
            px = tiff_io.to_rgb8(px, ch); samples = 3; photometric = 2
        elif color == "RGBA":
            px = tiff_io.to_rgba8(px, ch); samples = 4; photometric = 2; extra_alpha = True
        elif color == "CMYK":
            px = tiff_io.to_cmyk8(px, ch); samples = 5; photometric = 5
        else:
            px = tiff_io.to_rgb8(px, ch); samples = 3; photometric = 2
        write_comp = comp if comp in ("none", "deflate") else "none"
        if write_comp != comp:
            env_notes.setdefault("notes", []).append(
                f"Pillow unavailable: compression {comp} cannot be written by stdlib fallback; wrote {write_comp}")
        tiff_io.write_tiff(str(path), w, h, samples, px, compression=write_comp, dpi=dpi,
                           photometric=photometric, extra_alpha=extra_alpha)
        env_notes["tiff_writer"] = "stdlib-fallback"
    finally:
        try:
            tmp_png.unlink()
        except Exception:
            pass


def _gs_convert_pdf(src: Path, dst: Path, strategy: str):
    gs = shutil.which("gs")
    if not gs:
        return False
    cmd = [gs, "-q", "-dNOPAUSE", "-dBATCH", "-sDEVICE=pdfwrite",
           f"-sColorConversionStrategy={strategy}", "-dProcessColorModel=/Device" + ("CMYK" if strategy == "CMYK" else "Gray"),
           f"-sOutputFile={dst}", str(src)]
    try:
        r = subprocess_run(cmd, 120)
        return r and dst.exists() and dst.stat().st_size > 100
    except Exception:
        return False


def subprocess_run(cmd, timeout=120):
    import subprocess
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return r.returncode == 0
    except Exception:
        return False


def _export_vector(fig, path: Path, req, dpi, transparent, facecolor, env_notes):
    fmt = req["format"]
    color = preflight.norm_color(req.get("color_mode"))
    kwargs = dict(format=fmt, dpi=dpi, transparent=transparent, facecolor=facecolor)
    if fmt == "pdf":
        kwargs["metadata"] = {"Title": path.stem, "Creator": "weekly-skill export_artwork.py",
                              "Producer": "matplotlib"}
        fig.savefig(path, **kwargs)
        if color == "CMYK":
            tmp = path.with_suffix(".rgb.pdf")
            tmp.write_bytes(path.read_bytes())
            if _gs_convert_pdf(tmp, path, "CMYK"):
                env_notes.setdefault("notes", []).append("PDF CMYK via ghostscript")
            else:
                env_notes.setdefault("notes", []).append(
                    "color_mode=CMYK requested for PDF but ghostscript unavailable; exported RGB PDF")
            try:
                tmp.unlink()
            except Exception:
                pass
        elif color == "L":
            tmp = path.with_suffix(".rgb.pdf")
            tmp.write_bytes(path.read_bytes())
            if _gs_convert_pdf(tmp, path, "Gray"):
                env_notes.setdefault("notes", []).append("PDF grayscale via ghostscript")
            else:
                env_notes.setdefault("notes", []).append(
                    "color_mode=grayscale requested for PDF but ghostscript unavailable; exported RGB PDF")
            try:
                tmp.unlink()
            except Exception:
                pass
    elif fmt == "eps":
        # matplotlib 3.11 已移除 EPS 的 CMYK 选项；先导出 RGB，再做颜色算子换算
        fig.savefig(path, **kwargs)
        if color in ("CMYK", "L"):
            ok = _eps_recolor(path, color)
            if ok:
                env_notes.setdefault("notes", []).append(
                    f"EPS colour operators converted to {color} (setrgbcolor/setgray -> "
                    + ("setcmykcolor" if color == "CMYK" else "setgray") + ")")
            else:
                env_notes.setdefault("notes", []).append(
                    f"colour_mode={color} requested for EPS but no colour operators were rewritten")
    else:
        raise ValueError(f"unsupported vector format {fmt}")


def _eps_recolor(path: Path, mode: str) -> bool:
    """把 matplotlib 导出的 RGB EPS 的颜色算子改为 CMYK/灰度（保持矢量，不栅格化）。"""
    try:
        text = path.read_text(encoding="latin-1")
    except Exception:
        return False
    changed = 0

    def _fnum(x):
        s = f"{x:.4f}".rstrip("0").rstrip(".")
        return s if s not in ("", "-0") else "0"

    rgb_pat = re.compile(r"(?m)^([0-9.]+)[ \t]+([0-9.]+)[ \t]+([0-9.]+)[ \t]+setrgbcolor[ \t]*$")
    gray_pat = re.compile(r"(?m)^([0-9.]+)[ \t]+setgray[ \t]*$")

    def rgb_cmyk(m):
        nonlocal changed
        r, g, b = (float(m.group(i)) for i in (1, 2, 3))
        changed += 1
        return f"{_fnum(1 - r)} {_fnum(1 - g)} {_fnum(1 - b)} 0 setcmykcolor"

    def rgb_gray(m):
        nonlocal changed
        r, g, b = (float(m.group(i)) for i in (1, 2, 3))
        changed += 1
        return f"{_fnum(0.299 * r + 0.587 * g + 0.114 * b)} setgray"

    def gray_cmyk(m):
        nonlocal changed
        v = float(m.group(1))
        changed += 1
        return f"0 0 0 {_fnum(1 - v)} setcmykcolor"

    if mode == "CMYK":
        text = rgb_pat.sub(rgb_cmyk, text)
        text = gray_pat.sub(gray_cmyk, text)
    elif mode == "L":
        text = rgb_pat.sub(rgb_gray, text)
    else:
        return False
    path.write_text(text, encoding="latin-1")
    return changed > 0


def _preview(fig, out_dir: Path, exported: Path, fmt: str, dpi):
    """生成 preview.png 便于人工/多模态自检；不替代真实导出文件。"""
    preview = out_dir / "preview.png"
    try:
        if fmt == "tiff":
            try:
                from PIL import Image
                im = Image.open(exported)
                im = im.convert("RGB") if im.mode not in ("RGB", "L") else im
                im.thumbnail((1200, 1200))
                im.save(preview, "PNG")
                return preview.name, "Pillow thumbnail of exported TIFF"
            except ImportError:
                pass
        elif fmt == "pdf":
            pdftoppm = shutil.which("pdftoppm")
            if pdftoppm:
                r = subprocess_run([pdftoppm, "-png", "-r", "90", "-singlefile", str(exported),
                                    str(out_dir / "preview")], 120)
                if r and (out_dir / "preview.png").exists():
                    return preview.name, "pdftoppm render of exported PDF"
            gs = shutil.which("gs")
            if gs:
                r = subprocess_run([gs, "-q", "-dNOPAUSE", "-dBATCH", "-sDEVICE=png16m", "-r90",
                                    f"-sOutputFile={preview}", str(exported)], 120)
                if r and preview.exists():
                    return preview.name, "ghostscript render of exported PDF"
        elif fmt == "eps":
            gs = shutil.which("gs")
            if gs:
                r = subprocess_run([gs, "-q", "-dNOPAUSE", "-dBATCH", "-dEPSCrop", "-sDEVICE=png16m",
                                    "-r90", f"-sOutputFile={preview}", str(exported)], 120)
                if r and preview.exists():
                    return preview.name, "ghostscript render of exported EPS"
        # 兜底：同 Figure 低分辨率渲染（注明不是导出文件回读）
        fig.savefig(preview, format="png", dpi=min(dpi, 150), facecolor="white")
        return preview.name, "same Figure re-render (not a readback of the exported file)"
    except Exception as exc:
        note(f"preview failed: {exc}")
        return None, f"preview failed: {exc}"


# ==========================================================================
# 5. result.json / contract 辅助
# ==========================================================================
def find_case_contract(spec_path: Path):
    candidates = []
    for p in [Path("/input/case.json"), Path("/input/task.json"),
              spec_path.parent / "case.json", spec_path.parent.parent / "case.json",
              Path("/app/input/case.json")]:
        if p.exists() and p not in candidates:
            candidates.append(p)
    for p in candidates:
        try:
            data = load_json(str(p))
        except Exception:
            continue
        if isinstance(data, dict) and ("output_contract" in data or "case_id" in data):
            return data, str(p)
    return None, None


def fill_contract(data, contract, file_name, out_dir: Path):
    """按 output_contract 填写字段：优先使用契约里的相对路径，其次按字段名映射。"""
    filled = {}
    if isinstance(contract, dict):
        items = list(contract.items())
    elif isinstance(contract, list):
        items = [(str(x), x) for x in contract]
    else:
        return filled
    for name, spec in items:
        key_norm = spec_utils._norm(name)
        value = None
        if isinstance(spec, dict):
            if "value" in spec and isinstance(spec["value"], str):
                value = spec["value"]
            elif "path" in spec and isinstance(spec["path"], str):
                value = spec["path"]
            elif spec.get("type") == "path":
                value = None
        elif isinstance(spec, str) and re.search(r"\.(tiff?|pdf|eps|json|png|svg|md)$", spec, re.I):
            value = spec
        if value is None:
            if "preflight" in key_norm:
                value = "preflight.json"
            elif "result" in key_norm:
                value = "result.json"
            elif any(k in key_norm for k in ("file", "artwork", "figure", "export", "image", "output", "plot")):
                value = file_name
            elif "preview" in key_norm:
                value = "preview.png"
            elif "report" in key_norm:
                value = "preflight.json"
            else:
                value = file_name if name == "file" else None
        if value is not None:
            filled[name] = value
    return filled


def write_result(out_dir: Path, result: dict):
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ==========================================================================
# 6. main
# ==========================================================================
def main(argv=None):
    ap = argparse.ArgumentParser(description="Export scientific artwork per requirements and preflight it")
    ap.add_argument("requirements", help="requirements JSON")
    ap.add_argument("figure_script", help="python script providing make_figure()")
    ap.add_argument("outdir", help="output directory")
    ap.add_argument("--no-preview", action="store_true")
    args = ap.parse_args(argv)

    req_path = Path(args.requirements).resolve()
    script_path = Path(args.figure_script).resolve()
    out_dir = Path(args.outdir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    start = now_iso()
    result = {"case_id": None, "status": "failed", "started_at": start,
              "requirements_source": str(req_path), "figure_script": str(script_path),
              "output_dir": str(out_dir), "outputs": [], "limitations": []}
    preflight_result = None
    env_notes = {"python": sys.version.split()[0]}
    try:
        data = load_json(str(req_path))
    except Exception as exc:
        result["error"] = f"cannot read requirements JSON: {exc}"
        result["finished_at"] = now_iso()
        write_result(out_dir, result)
        print(json.dumps({"status": "failed", "error": result["error"]}, ensure_ascii=False))
        return 0

    req = resolve_requirements(data, str(req_path))
    case_data, case_path = find_case_contract(req_path)
    case_id = req.get("case_id")
    contract = None
    if isinstance(case_data, dict):
        case_id = case_data.get("case_id") or case_id
        contract = case_data.get("output_contract")
    if not case_id:
        case_id = req_path.stem
    result["case_id"] = str(case_id)

    fmt = req.get("format")
    file_name = req.get("file_name")
    if not file_name:
        file_name = "figure." + {"tiff": "tiff", "pdf": "pdf", "eps": "eps"}.get(fmt, "png")
        req["file_name"] = file_name
    out_path = out_dir / file_name

    result.update({"file": file_name, "exported_file": file_name, "figure": file_name,
                   "output": file_name, "format": fmt, "preflight": "preflight.json",
                   "requirements": req})

    try:
        if fmt not in ("tiff", "pdf", "eps"):
            raise RuntimeError(f"unsupported target format: {fmt!r} (supported: TIFF/PDF/EPS)")
        try:
            import matplotlib  # noqa: F401
        except Exception as exc:
            raise RuntimeError(f"matplotlib unavailable in this runtime: {exc}") from exc

        env_notes["matplotlib"] = __import__("matplotlib").__version__
        try:
            import PIL
            env_notes["pillow"] = PIL.__version__
        except Exception:
            env_notes["pillow"] = None
        env_notes["ghostscript"] = shutil.which("gs")
        env_notes["pdftoppm"] = shutil.which("pdftoppm")
        _configure_matplotlib(req, env_notes)

        module = _load_script(script_path)
        fig, how = _find_figure(module, data)
        if fig is None:
            raise RuntimeError("figure script did not yield a matplotlib Figure (make_figure() missing/returned None)")
        env_notes["figure_source"] = how

        dpi = req.get("dpi")
        if dpi is None:
            try:
                dpi = float(fig.dpi)
            except Exception:
                dpi = 300.0
            env_notes["dpi_defaulted_to_figure"] = dpi
        req["dpi"] = float(dpi)
        env_notes["dpi"] = req["dpi"]

        rewrites = _normalize_mixed_text(fig)
        if rewrites:
            env_notes["text_rewrites"] = rewrites
        fig = _apply_layout_and_style(fig, req, float(dpi), env_notes)
        req["transparent"] = _bool_or_none(req.get("transparent"))
        transparent = bool(req["transparent"])
        bg = req.get("background")
        facecolor = "none" if transparent else (bg or "white")

        metrics = measure_figure(fig, float(dpi), env_notes)
        metrics = _repair_layout(fig, req, float(dpi), env_notes, metrics)
        env_notes["layout_repairs"] = metrics.get("layout_repairs") or []
        env_notes["missing_glyphs"] = metrics.get("missing_glyphs") or []

        # ---- 导出 ----
        if fmt == "tiff":
            _export_tiff(fig, out_path, req, float(dpi), transparent, facecolor, env_notes)
        else:
            _export_vector(fig, out_path, req, float(dpi), transparent, facecolor, env_notes)
        if not out_path.exists() or out_path.stat().st_size == 0:
            raise RuntimeError("export produced no file")

        # ---- 真实文件预检 ----
        measured = preflight.measure_file(str(out_path))
        preflight_result = preflight.evaluate(req, measured, metrics)
        (out_dir / "preflight.json").write_text(
            json.dumps(preflight_result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        preview_name, preview_method = (None, "")
        if not args.no_preview:
            preview_name, preview_method = _preview(fig, out_dir, out_path, fmt, float(dpi))

        result.update({
            "status": "completed",
            "all_pass": preflight_result["all_pass"],
            "failed_checks": preflight_result["failed"],
            "preflight_summary": {k: v["pass"] for k, v in preflight_result["checks"].items()},
            "preview": preview_name,
            "preview_method": preview_method,
            "outputs": [file_name, "preflight.json", "result.json"] + ([preview_name] if preview_name else []),
            "absolute_paths": {**{k: str(out_dir / k) for k in [file_name, "preflight.json", "result.json"]}},
            "environment": env_notes,
            "limitations": preflight_result.get("unmapped_requirements", []),
        })
        if preview_name:
            result["absolute_paths"][preview_name] = str(out_dir / preview_name)
    except Exception as exc:
        import traceback
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["traceback"] = traceback.format_exc()[-4000:]
        result["environment"] = env_notes
        # 仍然写 preflight（如果文件存在也测量），保证任何输入都有 result.json
        if out_path.exists():
            try:
                measured = preflight.measure_file(str(out_path))
                preflight_result = preflight.evaluate(req, measured, {})
                (out_dir / "preflight.json").write_text(
                    json.dumps(preflight_result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                result["all_pass"] = False
                result["preflight"] = "preflight.json"
            except Exception:
                pass
        result["finished_at"] = now_iso()
        write_result(out_dir, result)
        print(json.dumps({"status": "failed", "error": result["error"], "result": str(out_dir / "result.json")},
                         ensure_ascii=False))
        return 0

    # 契约字段
    if contract is not None:
        filled = fill_contract(case_data or {}, contract, file_name, out_dir)
        result["output_contract"] = contract
        result["contract_field_map"] = filled
        for k, v in filled.items():
            if k not in result:
                result[k] = v
    if case_path:
        result["case_contract_source"] = case_path
    result["finished_at"] = now_iso()
    write_result(out_dir, result)
    print(json.dumps({
        "status": "completed", "file": str(out_path), "preflight": str(out_dir / "preflight.json"),
        "all_pass": result.get("all_pass"), "failed_checks": result.get("failed_checks"),
        "result": str(out_dir / "result.json"),
    }, ensure_ascii=False))
    return 0


def _bool_or_none(v):
    if v is None:
        return None
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("true", "yes", "1", "on", "transparent", "是", "需要"):
            return True
        if s in ("false", "no", "0", "off", "opaque", "否", "不需要", "白色", "white"):
            return False
    return bool(v)


if __name__ == "__main__":
    sys.exit(main())
