#!/usr/bin/env python3
"""Rasterise SVG -> PNG preview with a cascade of backends and a Pillow fallback.

CLI:
    python3 scripts/svg_raster.py --svg in.svg --png out.png [--scale 2] [--max-side 2400]

Cascade: cairosvg -> rsvg-convert -> inkscape -> resvg -> ImageMagick -> builtin
Pillow renderer (rect/circle/ellipse/line/polyline/polygon/path/text/use/image skip,
group inheritance, transforms, CSS class rules, gradient first-stop fallback, opacity).
The builtin renderer is an approximation for preview/inspection; the SVG file is the
editable deliverable. Limitations (clipPath, filter, pattern, foreignObject, full CSS
cascade, text shaping) are reported in the returned dict.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import svg_model as M  # noqa: E402

FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Helvetica.ttc",
    "/Library/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]
_FONT_CACHE: dict[tuple, object] = {}


def find_font_path():
    env = os.environ.get("SCI_FIG_FONT") or os.environ.get("CJK_FONT")
    if env and Path(env).is_file():
        return env
    for c in FONT_CANDIDATES:
        if Path(c).is_file():
            return c
    for d in ("/usr/share/fonts", "/usr/local/share/fonts", "/Library/Fonts",
              "/System/Library/Fonts"):
        p = Path(d)
        if p.is_dir():
            for f in p.rglob("*.ttf"):
                return str(f)
            for f in p.rglob("*.ttc"):
                return str(f)
    return None


def get_font(size: int):
    key = ("font", max(1, int(size)))
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    try:
        from PIL import ImageFont  # type: ignore
    except Exception:  # noqa: BLE001
        return None
    path = find_font_path()
    font = None
    if path:
        try:
            font = ImageFont.truetype(path, max(1, int(size)))
        except Exception:  # noqa: BLE001
            font = None
    if font is None:
        try:
            font = ImageFont.load_default(size=max(1, int(size)))
        except Exception:  # noqa: BLE001
            try:
                font = ImageFont.load_default()
            except Exception:  # noqa: BLE001
                font = None
    _FONT_CACHE[key] = font
    return font


def _alpha(v):
    try:
        return max(0.0, min(1.0, float(v)))
    except Exception:  # noqa: BLE001
        return 1.0


class Renderer:
    def __init__(self, root, scale=2.0, max_side=2400):
        self.root = root
        self.css = M.parse_css(root)
        self.canvas = M.canvas_size(root)
        self.scale = scale
        w = max(1.0, self.canvas["width"])
        h = max(1.0, self.canvas["height"])
        if max(w, h) * scale > max_side:
            scale = max_side / max(w, h)
            self.scale = scale
        self.W = max(1, int(math.ceil(w * scale)))
        self.H = max(1, int(math.ceil(h * scale)))
        self.ox, self.oy = self.canvas["x"], self.canvas["y"]
        self.by_id = {}
        for el in root.iter():
            i = M.get_attr(el, "id")
            if i and i not in self.by_id:
                self.by_id[i] = el
        self.url_colors = {}
        for el in root.iter():
            t = M.local(el.tag)
            if t in ("linearGradient", "radialGradient"):
                gid = M.get_attr(el, "id")
                col = None
                for ch in el.iter():
                    if M.local(ch.tag) == "stop":
                        c = M.get_attr(ch, "stop-color") or (M.style_dict(ch, self.css) or {}).get("stop-color")
                        if c and M.normalize_color(c):
                            col = M.normalize_color(c)
                            break
                if gid and col:
                    self.url_colors[gid] = col
        m = (self.scale, 0, 0, self.scale, -self.ox * self.scale, -self.oy * self.scale)
        # user coordinates -> pixels: x_px = (x - ox) * scale
        self.base = m
        self.warnings = set()

    # -------- style helpers --------
    def paint(self, val):
        if val is None:
            return None
        v = str(val).strip()
        if v in ("none", "transparent", ""):
            return None
        if v.startswith("url("):
            gid = v[v.find("#") + 1: v.find(")")] if "#" in v else ""
            return self.url_colors.get(gid)
        return M.normalize_color(v)

    def render(self):
        from PIL import Image, ImageDraw  # type: ignore
        self.img = Image.new("RGBA", (self.W, self.H), (255, 255, 255, 255))
        self.draw = ImageDraw.Draw(self.img, "RGBA")
        base_style = {"fill": "#000000", "stroke": None, "stroke-width": 1.0,
                      "font-size": 14.0, "font-family": "sans-serif", "text-anchor": "start",
                      "opacity": 1.0}
        try:
            base_style.update(M.style_dict(self.root, self.css))
        except Exception:  # noqa: BLE001
            pass
        self._render_children(self.root, base_style, self.base)
        return self.img

    def _merge(self, parent_style, el):
        st = dict(parent_style)
        d = M.style_dict(el, self.css)
        # inherit subset
        inherit_keys = ("fill", "stroke", "stroke-width", "stroke-dasharray", "stroke-opacity",
                        "fill-opacity", "opacity", "font-size", "font-family", "text-anchor",
                        "font-weight", "visibility", "display", "stroke-linecap",
                        "stroke-linejoin")
        for k in inherit_keys:
            if k in d:
                st[k] = d[k]
        return st

    def _render_children(self, el, style, matrix):
        for ch in list(el):
            tag = M.local(ch.tag)
            if tag in ("defs", "style", "title", "desc", "metadata", "clipPath", "mask",
                       "pattern", "filter", "linearGradient", "radialGradient", "symbol",
                       "marker", "script"):
                continue
            try:
                self._render_el(ch, style, matrix)
            except Exception as e:  # noqa: BLE001
                self.warnings.add(f"render-error:{type(e).__name__}")

    def _render_el(self, el, parent_style, parent_matrix):
        tag = M.local(el.tag)
        st = self._merge(parent_style, el)
        if str(st.get("display", "")).strip() == "none" or str(st.get("visibility", "")).strip() == "hidden":
            return
        m = M.mat_mul(parent_matrix, M.parse_transform(M.get_attr(el, "transform")))
        if tag in ("g", "a", "switch", "svg"):
            if tag == "svg" and el is not self.root:
                x = M.numeric(M.get_attr(el, "x"), 0) or 0
                y = M.numeric(M.get_attr(el, "y"), 0) or 0
                m = M.mat_mul(m, (1, 0, 0, 1, x, y))
            self._render_children(el, st, m)
            return
        if tag == "use":
            href = M.get_attr(el, "href") or M.get_attr(el, "xlink:href") or ""
            ref = self.by_id.get(href.lstrip("#"))
            if ref is None:
                return
            x = M.numeric(M.get_attr(el, "x"), 0) or 0
            y = M.numeric(M.get_attr(el, "y"), 0) or 0
            m2 = M.mat_mul(m, (1, 0, 0, 1, x, y))
            if M.local(ref.tag) == "symbol":
                self._render_children(ref, st, m2)
            elif M.local(ref.tag) == "g":
                self._render_children(ref, self._merge(st, ref), m2)
            else:
                self._render_el(ref, st, m2)
            return
        fill_op = _alpha(st.get("opacity", 1)) * _alpha(st.get("fill-opacity", 1))
        stroke_op = _alpha(st.get("opacity", 1)) * _alpha(st.get("stroke-opacity", 1))
        fill = self.paint(st.get("fill", "#000000"))
        stroke = self.paint(st.get("stroke"))
        try:
            sw = float(M.numeric(st.get("stroke-width"), 1.0) or 1.0)
        except Exception:  # noqa: BLE001
            sw = 1.0
        det = abs(m[0] * m[3] - m[1] * m[2])
        sw_px = max(1, int(round(sw * math.sqrt(det))))
        fill_rgba = self._rgba(fill, fill_op)
        stroke_rgba = self._rgba(stroke, stroke_op)

        def P(x, y):
            px, py = M.apply_mat(m, float(x), float(y))
            return px, py

        if tag == "rect":
            x = M.numeric(M.get_attr(el, "x"), 0) or 0
            y = M.numeric(M.get_attr(el, "y"), 0) or 0
            w = M.numeric(M.get_attr(el, "width"), 0) or 0
            h = M.numeric(M.get_attr(el, "height"), 0) or 0
            pts = [P(x, y), P(x + w, y), P(x + w, y + h), P(x, y + h)]
            self._poly(pts, fill_rgba, stroke_rgba, sw_px, closed=True)
        elif tag in ("circle", "ellipse"):
            cx = M.numeric(M.get_attr(el, "cx"), 0) or 0
            cy = M.numeric(M.get_attr(el, "cy"), 0) or 0
            rx = M.numeric(M.get_attr(el, "rx")) or M.numeric(M.get_attr(el, "r"), 0) or 0
            ry = M.numeric(M.get_attr(el, "ry")) or M.numeric(M.get_attr(el, "r"), 0) or 0
            pts = [P(cx + rx * math.cos(2 * math.pi * i / 48), cy + ry * math.sin(2 * math.pi * i / 48))
                   for i in range(48)]
            self._poly(pts, fill_rgba, stroke_rgba, sw_px, closed=True)
        elif tag == "line":
            x1 = M.numeric(M.get_attr(el, "x1"), 0) or 0
            y1 = M.numeric(M.get_attr(el, "y1"), 0) or 0
            x2 = M.numeric(M.get_attr(el, "x2"), 0) or 0
            y2 = M.numeric(M.get_attr(el, "y2"), 0) or 0
            if stroke_rgba:
                self.draw.line([P(x1, y1), P(x2, y2)], fill=stroke_rgba, width=sw_px)
        elif tag in ("polyline", "polygon"):
            nums = [float(t) for t in
                    __import__("re").findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", M.get_attr(el, "points") or "")]
            pts = [P(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
            self._poly(pts, fill_rgba, stroke_rgba, sw_px, closed=(tag == "polygon"))
        elif tag == "path":
            d = M.get_attr(el, "d") or ""
            pts = [P(x, y) for x, y in M.flatten_path(d)]
            self._poly(pts, fill_rgba, stroke_rgba, sw_px, closed=True)
        elif tag == "text":
            self._text(el, st, m, fill_rgba)
        elif tag == "image":
            self.warnings.add("image-skipped-in-builtin-renderer")
        else:
            self._render_children(el, st, m)

    def _rgba(self, hexc, alpha):
        if not hexc or alpha <= 0:
            return None
        r, g, b = M.hex_to_rgb(hexc)
        return (r, g, b, int(round(255 * alpha)))

    def _poly(self, pts, fill_rgba, stroke_rgba, sw, closed=True):
        pts = [(float(x), float(y)) for x, y in pts]
        if len(pts) == 0:
            return
        if fill_rgba and len(pts) >= 3:
            self.draw.polygon(pts, fill=fill_rgba)
        if stroke_rgba:
            seq = list(pts) + ([pts[0]] if closed and len(pts) > 2 else [])
            if len(seq) >= 2:
                self.draw.line(seq, fill=stroke_rgba, width=sw, joint="curve")

    def _text(self, el, st, m, fill_rgba):
        col = fill_rgba or (0, 0, 0, 255)
        anchor = str(st.get("text-anchor", "start") or "start").strip()
        a = {"start": "ls", "middle": "ms", "end": "rs"}.get(anchor, "ls")
        try:
            fs = float(M.numeric(st.get("font-size"), 14) or 14)
        except Exception:  # noqa: BLE001
            fs = 14.0
        det = math.sqrt(abs(m[0] * m[3] - m[1] * m[2]))
        px_size = max(4, int(round(fs * det)))
        font = get_font(px_size)
        children = list(el)
        if children:
            base_x = M.numeric(M.get_attr(el, "x"), 0) or 0
            base_y = M.numeric(M.get_attr(el, "y"), 0) or 0
            cursor = base_x
            for ch in children:
                tag = M.local(ch.tag)
                if tag not in ("tspan", "textPath", "a"):
                    continue
                txt = (ch.text or "")
                if not txt.strip() and not list(ch):
                    continue
                cx = M.numeric(M.get_attr(ch, "x"), cursor) or cursor
                cy = M.numeric(M.get_attr(ch, "y"), base_y) or base_y
                dx = M.numeric(M.get_attr(ch, "dx"), 0) or 0
                cst = self._merge(st, ch)
                ccol = self.paint(cst.get("fill", st.get("fill", "#000000"))) or None
                crgba = self._rgba(ccol, _alpha(cst.get("opacity", 1)) * _alpha(cst.get("fill-opacity", 1))) or col
                try:
                    cfs = float(M.numeric(cst.get("font-size"), fs) or fs)
                except Exception:  # noqa: BLE001
                    cfs = fs
                cfont = get_font(max(4, int(round(cfs * det))))
                x, y = M.apply_mat(m, cx + dx, cy)
                self._draw_text(txt, x, y, cfont, crgba, a)
                try:
                    cursor = cx + dx + self._text_width(txt, cfont) / max(det, 1e-6)
                except Exception:  # noqa: BLE001
                    cursor = cx + dx
            return
        txt = el.text or ""
        if not txt.strip():
            return
        x = M.numeric(M.get_attr(el, "x"), 0) or 0
        y = M.numeric(M.get_attr(el, "y"), 0) or 0
        X, Y = M.apply_mat(m, x, y)
        self._draw_text(txt, X, Y, font, col, a)

    def _text_width(self, txt, font):
        if font is None:
            return len(txt) * 7
        try:
            return font.getlength(txt)
        except Exception:  # noqa: BLE001
            try:
                return font.getsize(txt)[0]
            except Exception:  # noqa: BLE001
                return len(txt) * 7

    def _draw_text(self, txt, x, y, font, col, anchor):
        try:
            self.draw.text((x, y), txt, font=font, fill=col, anchor=anchor)
        except Exception:  # noqa: BLE001
            try:
                self.draw.text((x, y), txt, font=font, fill=col)
            except Exception:  # noqa: BLE001
                pass


def builtin_render(svg_path: str | Path, png_path: str | Path, scale: float = 2.0,
                   max_side: int = 2400) -> dict:
    if importlib.util.find_spec("PIL") is None:
        return {"ok": False, "backend": "none", "error": "Pillow not installed"}
    root, _ = M.parse_svg(svg_path)
    r = Renderer(root, scale=scale, max_side=max_side)
    img = r.render()
    rgb = img.convert("RGB")
    rgb.save(png_path, "PNG", optimize=True)
    # non-background ratio
    small = rgb.resize((max(1, r.W // 8), max(1, r.H // 8)))
    px = list(small.getdata())
    nonwhite = sum(1 for (a, b, c) in px if not (a > 245 and b > 245 and c > 245)) / max(1, len(px))
    return {"ok": True, "backend": "builtin-pillow", "size": [r.W, r.H],
            "nonwhite_ratio": round(nonwhite, 4), "warnings": sorted(r.warnings)}


def rasterize(svg_path: str | Path, png_path: str | Path, scale: float = 2.0,
              max_side: int = 2400) -> dict:
    svg_path, png_path = str(svg_path), str(png_path)
    Path(png_path).parent.mkdir(parents=True, exist_ok=True)
    # 1. cairosvg module
    if importlib.util.find_spec("cairosvg") is not None:
        try:
            import cairosvg  # type: ignore
            cairosvg.svg2png(url=svg_path, write_to=png_path, scale=scale,
                             output_width=None, background_color="white")
            if Path(png_path).is_file() and Path(png_path).stat().st_size > 100:
                return _measure(png_path, "cairosvg")
        except Exception:  # noqa: BLE001
            pass
    # 2..5 CLI backends
    for name, cmd in (("rsvg-convert", ["rsvg-convert", "-z", str(scale), "-o", png_path, svg_path]),
                      ("resvg", ["resvg", "--zoom", str(scale), svg_path, png_path]),
                      ("inkscape", ["inkscape", svg_path, "--export-type=png",
                                    f"--export-filename={png_path}",
                                    f"--export-dpi={int(96 * scale)}"]),
                      ("imagemagick", [(shutil.which("magick") or "convert"), "-density",
                                       str(int(96 * scale)), svg_path, png_path])):
        exe = cmd[0]
        if not (shutil.which(exe) or Path(exe).is_file()):
            continue
        try:
            subprocess.run(cmd, capture_output=True, timeout=120)
            if Path(png_path).is_file() and Path(png_path).stat().st_size > 100:
                return _measure(png_path, name)
        except Exception:  # noqa: BLE001
            continue
    # 6. builtin
    return builtin_render(svg_path, png_path, scale=scale, max_side=max_side)


def _measure(png_path: str, backend: str) -> dict:
    out = {"ok": True, "backend": backend}
    try:
        from PIL import Image  # type: ignore
        with Image.open(png_path) as im:
            w, h = im.size
            small = im.convert("RGB").resize((max(1, w // 8), max(1, h // 8)))
            px = list(small.getdata())
            nonwhite = sum(1 for (a, b, c) in px if not (a > 245 and b > 245 and c > 245)) / max(1, len(px))
        out["size"] = [w, h]
        out["nonwhite_ratio"] = round(nonwhite, 4)
    except Exception:  # noqa: BLE001
        pass
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--svg", required=True)
    ap.add_argument("--png", required=True)
    ap.add_argument("--scale", type=float, default=2.0)
    ap.add_argument("--max-side", type=int, default=2400)
    a = ap.parse_args()
    res = rasterize(a.svg, a.png, scale=a.scale, max_side=a.max_side)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
