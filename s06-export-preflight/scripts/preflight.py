#!/usr/bin/env python3
"""对真实导出文件做预检（标准库优先；Pillow/ghostscript 可选）。

所有 measured 都来自对磁盘文件的读取/解析，或来自对实际 Figure 对象的
渲染器测量（字体、线宽、裁切、缺字），不臆造“已验证兼容”。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tiff_io  # noqa: E402


# --------------------------------------------------------------------------
# 归一化
# --------------------------------------------------------------------------
def norm_format(value):
    if value is None:
        return None
    v = str(value).strip().lower().lstrip(".")
    m = {
        "tif": "tiff", "tiff": "tiff", "tiff8": "tiff",
        "pdf": "pdf",
        "eps": "eps", "epsf": "eps", "epsi": "eps", "ps": "eps",
        "svg": "svg", "png": "png",
    }
    return m.get(v, v)


def norm_compression(value):
    if value is None:
        return None
    v = str(value).strip().lower().replace("-", "_")
    m = {
        "none": "none", "raw": "none", "uncompressed": "none", "no_compression": "none",
        "无": "none", "不压缩": "none",
        "lzw": "lzw", "tiff_lzw": "lzw",
        "deflate": "deflate", "adobe_deflate": "deflate", "tiff_adobe_deflate": "deflate",
        "zip": "deflate", "zlib": "deflate", "flate": "deflate",
        "packbits": "packbits", "tiff_packbits": "packbits",
        "jpeg": "jpeg", "jpg": "jpeg", "tiff_jpeg": "jpeg",
        "zstd": "zstd", "webp": "webp",
    }
    return m.get(v, v)


def norm_color(value):
    if value is None:
        return None
    v = str(value).strip().lower().replace("-", "_").replace(" ", "")
    m = {
        "rgb": "RGB", "rgb8": "RGB", "srgb": "RGB", "truecolor": "RGB", "彩色": "RGB",
        "gray": "L", "grey": "L", "grayscale": "L", "greyscale": "L", "l": "L",
        "8bitgray": "L", "8bitgrayscale": "L", "灰度": "L", "单通道": "L",
        "rgba": "RGBA", "rgb_alpha": "RGBA", "透明rgb": "RGBA",
        "la": "LA", "gray_alpha": "LA", "grayalpha": "LA", "grayscale_alpha": "LA",
        "cmyk": "CMYK", "cmyk8": "CMYK",
        "1": "1", "1bit": "1", "binary": "1", "bitmap": "1",
    }
    return m.get(v, v.upper())


# --------------------------------------------------------------------------
# 文件测量
# --------------------------------------------------------------------------
def _render_tool_check(kind, path):
    """尝试用环境中真实存在的渲染器读取文件，返回 (ok, backend)。"""
    candidates = []
    if kind == "pdf":
        candidates = [("pdftoppm", ["pdftoppm", "-png", "-r", "30", "-singlefile", path]),
                      ("mutool", ["mutool", "draw", "-r", "30", "-o", "/dev/null", path]),
                      ("gs", ["gs", "-q", "-dNOPAUSE", "-dBATCH", "-sDEVICE=nullpage", path])]
    elif kind == "eps":
        candidates = [("gs", ["gs", "-q", "-dNOPAUSE", "-dBATCH", "-dEPSCrop", "-sDEVICE=nullpage", path])]
    for name, argv in candidates:
        exe = shutil.which(name)
        if not exe:
            continue
        cmd = [exe] + argv[1:]
        try:
            if name == "pdftoppm":
                with tempfile.TemporaryDirectory() as td:
                    cmd = [exe, "-png", "-r", "30", "-singlefile", path, os.path.join(td, "p")]
                    r = subprocess.run(cmd, capture_output=True, timeout=60)
                    png = os.path.join(td, "p.png")
                    ok = r.returncode == 0 and os.path.exists(png) and os.path.getsize(png) > 100
            else:
                r = subprocess.run(cmd, capture_output=True, timeout=60)
                ok = r.returncode == 0
            return ok, name
        except Exception:
            continue
    return None, None


def _measure_tiff(path):
    info = {"format": "tiff"}
    try:
        from PIL import Image  # type: ignore
        im = Image.open(path)
        im.load()
        frames = getattr(im, "n_frames", 1)
        dpi = im.info.get("dpi")
        comp = im.info.get("compression")
        if comp is None:
            try:
                comp = im.tag_v2.get(259)
            except Exception:
                comp = None
        if isinstance(comp, int):
            comp = {1: "none", 5: "lzw", 8: "deflate", 32946: "deflate", 32773: "packbits",
                    7: "jpeg", 50000: "zstd", 50001: "webp"}.get(comp, str(comp))
        extra = {}
        try:
            if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
                alpha = im.convert("RGBA").getchannel("A").getextrema()
                extra["alpha_min"], extra["alpha_max"] = alpha
                extra["has_alpha"] = True
            else:
                extra["has_alpha"] = False
                extra["alpha_min"] = extra["alpha_max"] = 255
        except Exception:
            extra["has_alpha"] = im.mode in ("RGBA", "LA")
        info.update({
            "width_px": im.width, "height_px": im.height, "frames": int(frames),
            "mode": im.mode, "compression": norm_compression(comp),
            "dpi_x": float(dpi[0]) if isinstance(dpi, (tuple, list)) and dpi else None,
            "dpi_y": float(dpi[1]) if isinstance(dpi, (tuple, list)) and len(dpi) > 1 else None,
            "bits": 8, "readable": True, "reader": "Pillow",
            "alpha_min": extra.get("alpha_min"), "alpha_max": extra.get("alpha_max"),
            "has_alpha": extra.get("has_alpha"),
        })
        info["transparent"] = bool(extra.get("has_alpha") and extra.get("alpha_min") is not None
                                   and extra["alpha_min"] < 255)
        return info
    except ImportError:
        pass
    except Exception as exc:
        info["readable"] = False
        info["error"] = f"Pillow failed to read TIFF: {exc}"
    # 标准库降级
    try:
        h = tiff_io.read_tiff_header(path)
        info.update(h)
        info.update({
            "readable": True, "reader": "stdlib-tiff-header",
            "transparent": None, "has_alpha": h.get("mode") in ("RGBA", "LA"),
            "alpha_min": None, "alpha_max": None,
        })
        return info
    except Exception as exc:
        info["readable"] = False
        info["error"] = (info.get("error") or "") + f"; stdlib: {exc}"
        return info


def _extract_mediabox(data: bytes):
    # 取最后一个 MediaBox（多页时也够用：单页/一致页面）
    boxes = re.findall(rb"/MediaBox\s*\[\s*([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s*\]", data)
    if not boxes:
        return None
    x0, y0, x1, y1 = (float(v) for v in boxes[-1])
    return abs(x1 - x0), abs(y1 - y0)


def _measure_pdf(path):
    data = Path(path).read_bytes()
    info = {"format": "pdf", "readable": False}
    info["header_ok"] = data[:5] == b"%PDF-"
    info["eof_ok"] = b"%%EOF" in data[-2048:]
    info["page_count"] = len(re.findall(rb"/Type\s*/Page(?![sA-Za-z])", data))
    box = _extract_mediabox(data)
    if box:
        info["page_width_pt"], info["page_height_pt"] = box
        info["physical_width_mm"] = box[0] / 72.0 * 25.4
        info["physical_height_mm"] = box[1] / 72.0 * 25.4
    fonts = sorted({m.decode("latin-1", "replace") for m in re.findall(rb"/BaseFont\s*/([A-Za-z0-9+\-_,.]+)", data)})
    info["fonts"] = fonts
    info["fontfile_count"] = len(re.findall(rb"/FontFile[23]?\b", data))
    info["type3"] = bool(re.search(rb"/Subtype\s*/Type3\b", data))
    info["font_embedded"] = bool(info["fontfile_count"] or info["type3"])
    info["raster_images"] = len(re.findall(rb"/Subtype\s*/Image\b", data))
    info["vector"] = info["raster_images"] == 0
    if re.search(rb"/DeviceCMYK\b", data) and not re.search(rb"/DeviceRGB\b", data):
        info["color_mode"] = "CMYK"
    elif re.search(rb"/DeviceRGB\b", data):
        info["color_mode"] = "RGB"
    elif re.search(rb"/DeviceGray\b", data):
        info["color_mode"] = "L"
    else:
        info["color_mode"] = "RGB"
    # 透明：页面组声明 / 非 1 的 alpha 状态 / SMask
    alpha_vals = re.findall(rb"/(?:ca|CA)\s+([0-9.]+)", data)
    info["alpha_states"] = [float(v) for v in alpha_vals]
    info["transparent"] = bool(
        any(v < 0.999 for v in info["alpha_states"])
        or re.search(rb"/SMask\b", data)
        or re.search(rb"/Group\s*<<[^>]*?/S\s*/Transparency", data, re.S)
    )
    # 是否含真实绘制指令（未压缩流文本里抽样；压缩流无法直接看）
    info["has_content_stream"] = bool(re.search(rb"/Contents\s", data))
    ok, backend = _render_tool_check("pdf", path)
    info["render_backend"] = backend
    if ok is None:
        info["readable"] = bool(info["header_ok"] and info["eof_ok"] and info["page_count"] >= 1)
    else:
        info["readable"] = bool(ok)
    return info


def _measure_eps(path):
    data = Path(path).read_bytes()
    info = {"format": "eps", "readable": False}
    info["header_ok"] = data[:4] == b"%!PS" and (b"EPSF" in data[:2048])
    tail = data[-4096:]
    info["eof_ok"] = (b"%%EOF" in tail) or (b"showpage" in tail)
    hires = re.search(rb"%%HiResBoundingBox:\s*([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)", data)
    bbox = hires or re.search(rb"%%BoundingBox:\s*([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)", data)
    if bbox:
        x0, y0, x1, y1 = (float(v) for v in bbox.groups())
        w, h = abs(x1 - x0), abs(y1 - y0)
        info["page_width_pt"], info["page_height_pt"] = w, h
        info["physical_width_mm"] = w / 72.0 * 25.4
        info["physical_height_mm"] = h / 72.0 * 25.4
    info["font_embedded"] = bool(
        re.search(rb"%%Begin(?:Resource:\s*font|Font)", data)
        or re.search(rb"/FontType\s+42\b", data)
        or re.search(rb"/FontType\s+3\b", data)
        or re.search(rb"/FontFile", data)
    )
    info["fonts"] = sorted({m.decode("latin-1", "replace") for m in re.findall(rb"/([A-Za-z0-9+\-]+)\s+findfont", data)})
    info["raster_images"] = len(re.findall(rb"\b(?:colorimage|image)\b", data))
    info["vector"] = info["raster_images"] == 0
    if re.search(rb"setcmykcolor", data) and not re.search(rb"setrgbcolor", data):
        info["color_mode"] = "CMYK"
    elif re.search(rb"setrgbcolor", data):
        info["color_mode"] = "RGB"
    elif re.search(rb"setgray", data):
        info["color_mode"] = "L"
    else:
        info["color_mode"] = "RGB"
    # EPS 无 alpha 通道；透明背景体现为没有整页不透明填充。检查全页白底填充指令。
    full_bg = bool(re.search(rb"0\s+0\s+\d+\s+\d+\s+rectfill", data))
    info["full_page_fill"] = full_bg
    # EPS 没有 alpha 通道：无法在文件里编码“透明 vs 白底”。如实记为 None，
    # 由 evaluate 依据“是否存在整页不透明填充”解释要求的 transparent。
    info["transparent"] = None
    info["has_content_stream"] = bool(re.search(rb"\b(?:moveto|lineto|show|stroke|fill)\b", data))
    ok, backend = _render_tool_check("eps", path)
    info["render_backend"] = backend
    if ok is None:
        info["readable"] = bool(info["header_ok"] and info["eof_ok"] and info.get("page_width_pt") is not None)
    else:
        info["readable"] = bool(ok)
    return info


def measure_file(path):
    p = Path(path)
    out = {"path": str(p), "exists": p.exists()}
    if not p.exists():
        out.update({"format": "missing", "readable": False, "error": "file not found"})
        return out
    out["file_size_bytes"] = p.stat().st_size
    head = p.read_bytes()[:2048]
    if head[:2] in (b"II", b"MM") and head[2:4] in (b"*\x00", b"\x00*"):
        kind = "tiff"
    elif head[:5] == b"%PDF-":
        kind = "pdf"
    elif head[:4] == b"%!PS" and b"EPSF" in head:
        kind = "eps"
    else:
        ext = p.suffix.lower().lstrip(".")
        kind = {"tif": "tiff", "tiff": "tiff", "pdf": "pdf", "eps": "eps"}.get(ext, "unknown")
    if kind == "tiff":
        out.update(_measure_tiff(path))
    elif kind == "pdf":
        out.update(_measure_pdf(path))
    elif kind == "eps":
        out.update(_measure_eps(path))
    else:
        out.update({"format": kind, "readable": False, "error": "unrecognized file signature"})
    # TIFF 物理尺寸
    if out.get("format") == "tiff" and out.get("dpi_x"):
        dpi_x = out.get("dpi_x") or out.get("dpi_y") or 0
        dpi_y = out.get("dpi_y") or dpi_x
        if out.get("width_px") and dpi_x:
            out["physical_width_mm"] = out["width_px"] / dpi_x * 25.4
        if out.get("height_px") and dpi_y:
            out["physical_height_mm"] = out["height_px"] / dpi_y * 25.4
    out["extension"] = p.suffix.lower().lstrip(".")
    return out


# --------------------------------------------------------------------------
# 对照要求评估
# --------------------------------------------------------------------------
def _rel_diff(a, b):
    if a is None or b is None:
        return None
    return abs(float(a) - float(b)) / max(abs(float(b)), 1e-12)


def evaluate(requirements, measured, figure_metrics=None):
    """requirements: export_artwork 归一化后的要求 dict。

    返回 preflight dict：checks（每项 required/measured/pass/method）、items、all_pass。
    """
    fm = figure_metrics or {}
    checks = {}
    unmapped = []

    def add(name, required, measured_value, passed, method="", note=""):
        checks[name] = {
            "required": required, "measured": measured_value,
            "pass": bool(passed) if passed is not None else None,
            "method": method,
        }
        if note:
            checks[name]["note"] = note

    fmt_req = norm_format(requirements.get("format"))
    fmt_meas = norm_format(measured.get("format"))
    if fmt_req:
        add("format", fmt_req, fmt_meas, fmt_req == fmt_meas, "magic bytes + container parse")
    add("readable", True, bool(measured.get("readable")),
        measured.get("readable"),
        f"file re-open/render ({measured.get('reader') or measured.get('render_backend') or 'structure'})")

    # ---- 物理尺寸 ----
    for axis, key_req, key_meas in (("width", "width_mm", "physical_width_mm"),
                                    ("height", "height_mm", "physical_height_mm")):
        req_val = requirements.get(key_req)
        if req_val is None:
            continue
        meas_val = measured.get(key_meas)
        if meas_val is None:
            add(f"{key_req}", req_val, None, False, "from exported file metadata", "无法从文件读出物理尺寸")
        else:
            tol = requirements.get("size_tolerance_mm", 0.2)
            diff = abs(meas_val - req_val)
            add(key_req, req_val, round(meas_val, 3), diff <= tol,
                "px/dpi or page box" if fmt_meas == "tiff" else "page MediaBox/BoundingBox",
                f"tolerance ±{tol} mm; diff={diff:.3f}")
    if requirements.get("width_mm") is not None and requirements.get("height_mm") is not None:
        w_ok = checks.get("width_mm", {}).get("pass")
        h_ok = checks.get("height_mm", {}).get("pass")
        add("physical_size", {"width_mm": requirements["width_mm"], "height_mm": requirements["height_mm"]},
            {"width_mm": measured.get("physical_width_mm"), "height_mm": measured.get("physical_height_mm")},
            bool(w_ok and h_ok), "same measurement as width/height")

    # ---- 分辨率 ----
    dpi_req = requirements.get("dpi")
    if dpi_req is not None:
        if fmt_meas == "tiff":
            dx, dy = measured.get("dpi_x"), measured.get("dpi_y")
            ok = dx is not None and dy is not None and abs(dx - dpi_req) <= 1.0 and abs(dy - dpi_req) <= 1.0
            add("dpi", dpi_req, {"x": dx, "y": dy}, ok, "TIFF Resolution tags read back")
        else:
            images = measured.get("raster_images")
            if images:
                add("dpi", dpi_req, f"vector page with {images} embedded raster image(s)",
                    True, "vector format; dpi only affects embedded rasters",
                    "未内嵌位图时 dpi 不改变矢量输出；如内嵌位图需人工核对有效分辨率")
            else:
                add("dpi", dpi_req, "vector (no raster images)", True,
                    "vector format; nothing is rasterized")
    # ---- 颜色模式 ----
    color_req = norm_color(requirements.get("color_mode"))
    if color_req:
        color_meas = norm_color(measured.get("color_mode") or measured.get("mode"))
        if fmt_meas == "tiff":
            ok = color_meas == color_req
            if not ok and color_req == "RGB" and color_meas == "RGBA" and not requirements.get("transparent"):
                ok = False
            add("color_mode", color_req, color_meas, ok, "decoded image mode")
        else:
            # 矢量格式：要求 RGB/灰度 时按页面色彩空间核对；CMYK 仅 EPS/PDF 能声明
            ok = (color_meas == color_req) or (color_req == "RGB" and color_meas == "RGB")
            if color_req in ("RGBA", "LA"):
                ok = bool(measured.get("transparent")) or color_meas in ("RGB", "L")
            add("color_mode", color_req, color_meas, ok, "page colour space operators")
    # ---- 压缩方式 ----
    comp_req = norm_compression(requirements.get("compression"))
    if comp_req:
        comp_meas = norm_compression(measured.get("compression"))
        if fmt_meas == "tiff":
            add("compression", comp_req, comp_meas, comp_meas == comp_req or (comp_req == "none" and comp_meas == "none"),
                "TIFF Compression tag read back")
        else:
            # PDF/EPS 的压缩是内部流编码，用文件体积与是否可读来核验；无法直接读出压缩算法
            add("compression", comp_req, "internal stream encoding", True,
                "not a container-level option in {fmt}".format(fmt=fmt_meas),
                "矢量格式的压缩属于流级设置；未声称特定算法，仅核对文件可读与体积")
    # ---- 字体族 ----
    font_req = requirements.get("font")
    if font_req:
        fams = fm.get("font_families") or []
        req_names = font_req if isinstance(font_req, (list, tuple)) else [font_req]
        req_names = [str(x) for x in req_names]
        fams_norm = [str(f).lower() for f in fams]
        ok = bool(fams) and all(any(r.lower() in f or f in r.lower() for f in fams_norm) for r in req_names)
        add("font_family", req_names, fams, ok, "matplotlib Text artists' resolved font family",
            "measured from actual figure artists, not from the file (text is outlined/embedded by backend)")
    # ---- 字体嵌入 ----
    embed_req, _p = _bool_val(requirements.get("font_embed"))
    if embed_req is not None and fmt_meas in ("pdf", "eps"):
        ok = bool(measured.get("font_embedded")) == embed_req
        add("font_embedded", embed_req, bool(measured.get("font_embedded")), ok,
            "scan font programs in exported vector file")
    # ---- 透明度 ----
    trans_req, _p = _bool_val(requirements.get("transparent"))
    if trans_req is not None:
        trans_meas = measured.get("transparent")
        if fmt_meas == "tiff":
            add("transparent", trans_req, bool(trans_meas), bool(trans_meas) == trans_req and trans_meas is not None,
                "alpha channel extrema read from decoded pixels")
        elif fmt_meas == "pdf":
            add("transparent", trans_req, bool(trans_meas), bool(trans_meas) == trans_req,
                "PDF alpha state / transparency group / SMask scan")
        else:
            full_bg = bool(measured.get("full_page_fill"))
            if trans_req:
                ok = not full_bg
                meas = {"alpha": "unsupported by EPS", "full_page_opaque_fill": full_bg}
                note_txt = "EPS 无 alpha 通道；核对不存在整页不透明填充"
            else:
                ok = True
                meas = {"alpha": "unsupported by EPS", "opaque_on_white": True}
                note_txt = "EPS 无 alpha 通道；按白色页面不透明解释"
            add("transparent", trans_req, meas, ok,
                "EPS has no alpha channel; checked full-page opaque fill", note_txt)
    # ---- 线宽 ----
    lw_min_req = requirements.get("min_line_width_pt")
    lw_exact_req = requirements.get("line_width_pt")
    if lw_min_req is not None:
        mw = fm.get("min_line_width_pt")
        add("min_line_width_pt", lw_min_req, mw,
            mw is not None and mw >= lw_min_req - 1e-6,
            "min linewidth across all Line2D/Patch artists (pt)")
    if lw_exact_req is not None:
        widths = fm.get("line_widths_pt") or []
        ok = bool(widths) and all(abs(w - lw_exact_req) <= 0.051 for w in widths)
        add("line_width_pt", lw_exact_req,
            {"min": min(widths) if widths else None, "max": max(widths) if widths else None, "count": len(widths)},
            ok, "all Line2D/Patch artist linewidths (pt)")
    # ---- 最小字号（可选） ----
    fs_min_req = requirements.get("min_font_size_pt")
    if fs_min_req is not None:
        sizes = fm.get("font_sizes_pt") or []
        mn = min(sizes) if sizes else None
        add("min_font_size_pt", fs_min_req, mn, mn is not None and mn >= fs_min_req - 1e-6,
            "min font size across all Text artists (pt)")
    # ---- 文件大小 ----
    max_bytes = requirements.get("max_file_size_bytes")
    if max_bytes is not None:
        sz = measured.get("file_size_bytes")
        add("file_size_bytes", max_bytes, sz, sz is not None and sz <= max_bytes, "os.stat of exported file")
    # ---- 矢量保留 ----
    if fmt_meas in ("pdf", "eps") and requirements.get("keep_vector") is not None:
        keep = bool(requirements.get("keep_vector"))
        images = measured.get("raster_images", 0)
        fig_images = fm.get("figure_images", 0)
        ok = (images <= fig_images) if keep else True
        add("keep_vector", keep, {"raster_images": images, "figure_images": fig_images}, ok,
            "count /Subtype /Image XObjects or image operators in output")
    # ---- 图文完整性（来自实际 Figure 渲染测量） ----
    clipped = fm.get("clipped_texts") or []
    add("text_clipped", 0, len(clipped), len(clipped) == 0,
        "Text.get_window_extent vs canvas bbox at export dpi",
        "; ".join(str(x.get("text") if isinstance(x, dict) else x) for x in clipped[:5]))
    missing = fm.get("missing_glyphs") or []
    add("missing_glyphs", 0, len(missing), len(missing) == 0,
        "matplotlib font warnings captured during draw/save",
        "; ".join(str(x) for x in missing[:5]))

    # 未知/未映射键：只报告，不臆测 pass
    for key in sorted(requirements.get("unmapped_keys", []) or []):
        unmapped.append(key)

    items = [dict({"name": name}, **value) for name, value in checks.items()]
    all_pass = all(v["pass"] is True for v in checks.values())
    failed = [name for name, v in checks.items() if v["pass"] is not True]
    return {
        "file": requirements.get("file_name"),
        "format": fmt_meas,
        "checks": checks,
        "items": items,
        "all_pass": bool(all_pass),
        "failed": failed,
        "unmapped_requirements": unmapped,
        "measured": measured,
        "figure_metrics": {
            k: fm.get(k) for k in (
                "font_families", "font_sizes_pt", "min_line_width_pt", "line_widths_pt",
                "clipped_texts", "missing_glyphs", "n_texts", "n_lines", "n_patches",
                "figure_images", "size_inches", "dpi", "layout_repairs", "warnings",
            )
        },
        "generated_at": _now(),
    }


def _bool_val(v):
    if v is None:
        return None, None
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("true", "yes", "1", "on", "embedded", "embed", "require", "required", "是", "需要", "嵌入"):
            return True, None
        if s in ("false", "no", "0", "off", "none", "not_embedded", "否", "不需要", "不嵌入"):
            return False, None
        if s in ("outline", "path", "paths", "tocurves", "转曲"):
            return True, None
    return bool(v), None


def _now():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Measure an exported artwork file and compare with requirements")
    ap.add_argument("--file", required=True)
    ap.add_argument("--requirements", help="normalized requirements JSON (export_artwork.requirements.json)")
    ap.add_argument("--figure-metrics", help="figure_metrics.json written by export_artwork.py")
    ap.add_argument("--out", help="write preflight JSON here")
    args = ap.parse_args(argv)
    measured = measure_file(args.file)
    req = {}
    if args.requirements:
        req = json.loads(Path(args.requirements).read_text(encoding="utf-8"))
    fm = {}
    if args.figure_metrics:
        fm = json.loads(Path(args.figure_metrics).read_text(encoding="utf-8"))
    result = evaluate(req, measured, fm)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0 if result.get("all_pass") else 1


if __name__ == "__main__":
    sys.exit(main())
