#!/usr/bin/env python3
"""figlib.py - small drawing/Q&A helper shared by the scientific-figure skills.

Only stdlib + Pillow are required for the primary (PIL) raster backend.  If
Pillow is missing the same drawing program can still be written as SVG and
rasterised through cairosvg / rsvg-convert / inkscape / ImageMagick.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# --------------------------------------------------------------------------
# tiny IO helpers
# --------------------------------------------------------------------------


def read_json(path, default=None):
    p = Path(path)
    if not p.exists():
        return default
    with open(p, "r", encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path, obj, indent=2):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=indent)
        fh.write("\n")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------
# fonts
# --------------------------------------------------------------------------

_CJK_STEMS = [
    "notosanscjk", "notoserifcjk", "sourcehansans", "sourcehanserif",
    "wqy-zenhei", "wqy-microhei", "pingfang", "hiragino sans gb", "stheit",
    "songti", "simhei", "arial unicode", "droidsansfallback", "msyh",
    "uming", "ukai", "heiti", "notosanssc", "notoserifsc",
]
_LATIN_STEMS = [
    "dejavusans", "liberationsans", "notosans-regular", "notosans-bold",
    "notosans-italic", "notosans.ttf", "arial unicode", "arial.ttf",
    "arial bold", "helvetica", "freesans", "verdana", "tahoma",
]
# Names that contain a stem but belong to another script (e.g. NotoSansArmenian).
_SCRIPT_NOISE = (
    "armenian", "georgian", "hebrew", "arabic", "devanagari", "thai", "lao",
    "myanmar", "khmer", "ethiopic", "bengali", "tamil", "telugu", "kannada",
    "sinhala", "mono", "symbol", "dingbat", "emoji", "italic", "oblique",
)

_FONT_CACHE = {}


def _glyph_ok(path, ch):
    """True when the font really contains a glyph for ch (PIL-based)."""
    try:
        from PIL import ImageFont
        f = ImageFont.truetype(path, 40)
        m1 = bytes(f.getmask(ch))
        m0 = bytes(f.getmask("\u0378"))
        if not m1:
            return False
        return m1 != m0
    except Exception:
        return True

_CJK_SPECIFIC = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
]
_LATIN_SPECIFIC = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/HelveticaNeue.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
]


def _run(cmd, timeout=10):
    try:
        return subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout
        ).stdout.strip()
    except Exception:
        return ""


def _fc_match(query):
    if not shutil.which("fc-match"):
        return ""
    out = _run(["fc-match", "-f", "%{file}", query])
    return out if out and os.path.exists(out) else ""


def fc_match(query):
    """Public wrapper: resolve a fontconfig family name to a font file path."""
    return _fc_match(query)


def glyph_ok(path, ch="A"):
    """Public wrapper: does the font at `path` contain a real glyph for ch?"""
    return bool(path) and os.path.exists(path) and _glyph_ok(path, ch)


def _iter_font_files(roots, max_depth=4):
    seen = 0
    for root in roots:
        if not os.path.isdir(root):
            continue
        root_depth = root.rstrip("/").count("/")
        for dirpath, dirnames, filenames in os.walk(root):
            if dirpath.count("/") - root_depth > max_depth:
                dirnames[:] = []
                continue
            for name in filenames:
                if name.lower().endswith((".ttf", ".otf", ".ttc")):
                    yield os.path.join(dirpath, name)
                    seen += 1
                    if seen > 6000:
                        return


def find_font(cjk=False, bold=False, preferred=None):
    """Return a path to a usable font file, or '' when none can be found."""
    key = (bool(cjk), bool(bold), preferred or "")
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]

    sample = "\u56fe" if cjk else "A"
    env_keys = ["SCI_FIG_CJK_FONT", "SCI_FIG_FONT"] if cjk else \
        ["SCI_FIG_LATIN_FONT", "SCI_FIG_FONT"]
    if preferred:
        env_keys = ["SCI_FIG_FONT"] + env_keys
    candidates = []
    for name in env_keys:
        value = os.environ.get(name, "")
        if value and os.path.exists(value):
            candidates.append(value)
    if preferred:
        hit = _fc_match(preferred)
        if hit:
            candidates.append(hit)
        candidates += [p for p in (_CJK_SPECIFIC if cjk else _LATIN_SPECIFIC)
                       if os.path.exists(p)]

    # fontconfig queries (explicit families only; avoids wrong-script matches)
    if cjk:
        queries = ["Noto Sans CJK SC", "Source Han Sans SC", "Noto Serif CJK SC",
                   "WenQuanYi Zen Hei", "PingFang SC", "Hiragino Sans GB",
                   "Arial Unicode MS"]
    else:
        queries = ["DejaVu Sans", "Liberation Sans", "Arial", "Helvetica",
                   "FreeSans"]
    if bold:
        queries = [q + ":weight=bold" for q in queries[:3]] + queries
    for q in queries:
        hit = _fc_match(q)
        if hit:
            candidates.append(hit)

    # walk well-known font directories
    roots = ["/usr/share/fonts", "/usr/local/share/fonts", "/Library/Fonts",
             "/System/Library/Fonts", os.path.expanduser("~/.fonts"),
             os.path.expanduser("~/.local/share/fonts")]
    stems = _CJK_STEMS if cjk else _LATIN_STEMS
    walked = []
    for path in _iter_font_files(roots, max_depth=4):
        base = os.path.basename(path).lower()
        if any(s in base for s in stems) and not any(x in base for x in _SCRIPT_NOISE):
            score = 0
            if base.endswith((".ttf", ".otf")):
                score += 1
            if ("bold" in base) == bool(bold):
                score += 3
            if any(s in base for s in stems[:3]):
                score += 1
            walked.append((-score, path))
    walked.sort()
    candidates += [p for _, p in walked]

    # verify glyph coverage and pick the first usable candidate
    for path in candidates:
        if path and os.path.exists(path) and _glyph_ok(path, sample):
            _FONT_CACHE[key] = path
            return path
    _FONT_CACHE[key] = ""
    return ""


def has_cjk(text):
    return any("\u3400" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f"
               or "\uff00" <= ch <= "\uffef" for ch in text)


def _heuristic_width(text, size):
    w = 0.0
    for ch in text:
        if ch == " ":
            w += 0.31 * size
        elif "\u3400" <= ch <= "\u9fff" or "\uff00" <= ch <= "\uffef":
            w += 1.0 * size
        elif ch in "ilI.,:;'|!":
            w += 0.28 * size
        elif ch in "mwMW@":
            w += 0.9 * size
        else:
            w += 0.56 * size
    return w


def text_width(text, size, font_path="", bold=False):
    """Width in px of a single line."""
    try:
        from PIL import ImageFont

        if font_path:
            font = ImageFont.truetype(font_path, int(max(1, size)))
            try:
                return float(font.getlength(text))
            except Exception:
                bbox = font.getbbox(text)
                return float(bbox[2] - bbox[0])
    except Exception:
        pass
    return _heuristic_width(text, size)


_TOKEN_RE = re.compile(r"[A-Za-z0-9._%+\-–—/]+|\s+|.", re.S)


def _greedy_wrap(para, max_width, size, font_path, bold, break_long_words=True):
    out = []
    if text_width(para, size, font_path, bold) <= max_width:
        return [para.strip()]
    tokens = _TOKEN_RE.findall(para)
    cur = ""
    for tok in tokens:
        trial = cur + tok
        if text_width(trial.rstrip(), size, font_path, bold) <= max_width or not cur:
            if not cur and text_width(tok.rstrip(), size, font_path, bold) > max_width:
                # very long token: hard split (only possible for single long words)
                if not break_long_words:
                    out.append(tok.strip())
                    cur = ""
                    continue
                piece = ""
                for ch in tok:
                    if text_width(piece + ch, size, font_path, bold) <= max_width or not piece:
                        piece += ch
                    else:
                        out.append(piece.rstrip())
                        piece = ch
                cur = piece
            else:
                cur = trial
        else:
            out.append(cur.rstrip())
            cur = tok.lstrip() if tok.strip() else ""
    if cur.strip():
        out.append(cur.strip())
    return out


def wrap_text(text, max_width, size, font_path="", bold=False,
              max_lines=0, break_long_words=True, balance=True):
    """Greedy word wrap that also breaks CJK text per character.

    Returns a list of lines.  Explicit newlines are preserved.  When a single
    paragraph wraps to several lines, a balanced variant with the same line
    count is preferred (avoids a lone 2-character last line); long Latin words
    are never split just to balance.
    """
    text = str(text)
    lines = []
    for para in text.split("\n"):
        if not para.strip():
            lines.append("")
            continue
        piece = _greedy_wrap(para, max_width, size, font_path, bold, break_long_words)
        if balance and len(piece) > 1 and max_lines == 0 and "\n" not in para:
            tokens = [t for t in _TOKEN_RE.findall(para) if t.strip()]
            longest = max([text_width(t.strip(), size, font_path, bold) for t in tokens]
                          or [0])
            total = sum(text_width(l, size, font_path, bold) for l in piece)
            best = None
            for factor in (1.0, 1.06, 1.12, 1.18, 1.25, 1.35):
                target = total / len(piece) * factor
                if target < longest + 1.0 or target > max_width:
                    continue
                alt = _greedy_wrap(para, target, size, font_path, bold, break_long_words)
                if len(alt) != len(piece):
                    continue
                # no token may be wider than the target (=> no word was hard-split)
                if not all(text_width(t.strip(), size, font_path, bold) <= target
                           for t in tokens):
                    continue
                widest = max([text_width(l, size, font_path, bold) for l in alt] or [0])
                if best is None or widest < best[0]:
                    best = (widest, alt)
            if best:
                piece = best[1]
        lines.extend(piece)
    lines = [ln for ln in lines if ln != ""] if max_lines else lines
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]
    return lines


def fit_text(text, max_width, max_height, max_size, min_size=14,
             font_path="", bold=False, line_spacing=1.25, max_lines=0):
    """Find the largest font size whose wrapped text fits the box."""
    size = int(max_size)
    while size >= min_size:
        lines = wrap_text(text, max_width - 4, size, font_path, bold, max_lines)
        h = len(lines) * size * line_spacing
        w = max([text_width(l, size, font_path, bold) for l in lines] or [0])
        if w <= max_width and h <= max_height:
            return size, lines
        size -= 1
    lines = wrap_text(text, max_width - 4, min_size, font_path, bold, max_lines)
    return min_size, lines


# --------------------------------------------------------------------------
# colour helpers
# --------------------------------------------------------------------------


def hex_mix(a, b, t):
    a = a.lstrip("#")
    b = b.lstrip("#")
    ca = [int(a[i:i + 2], 16) for i in (0, 2, 4)]
    cb = [int(b[i:i + 2], 16) for i in (0, 2, 4)]
    cc = [int(round(ca[i] * (1 - t) + cb[i] * t)) for i in range(3)]
    return "#%02X%02X%02X" % tuple(cc)


def hex_luma(color):
    c = color.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


# --------------------------------------------------------------------------
# drawing program
# --------------------------------------------------------------------------


def italic_font(font_path):
    """Best-effort italic font file for a given normal font path."""
    if not font_path:
        return font_path
    p = str(font_path)
    cands = []
    for a, b in (("Regular", "Italic"), ("regular", "italic"), ("-Regular", "-Italic"),
                 (" Bold", " Bold Italic"), ("Bold", "BoldItalic")):
        if a in p:
            cands.append(p.replace(a, b))
    base = os.path.dirname(p)
    for name in ("Arial Italic.ttf", "DejaVuSans-Oblique.ttf", "Helvetica-Oblique.ttf",
                 "NotoSans-Italic.ttf", "SourceHanSans-Italic.otf"):
        cands.append(os.path.join(base, name))
    for extra in ("/Library/Fonts/Arial Italic.ttf",
                  "/System/Library/Fonts/Supplemental/Arial Italic.ttf"):
        cands.append(extra)
    for c in cands:
        if os.path.exists(c):
            return c
    return p


class Figure(object):
    """A tiny retained-mode drawing program rendered to PIL and to SVG."""

    def __init__(self, width, height, background="#FFFFFF"):
        self.width = int(round(width))
        self.height = int(round(height))
        self.background = background
        self.ops = []

    # -- primitives ------------------------------------------------------
    def rect(self, x, y, w, h, fill="#FFFFFF", stroke="#000000", sw=2.0, r=0.0):
        self.ops.append({"op": "rect", "x": x, "y": y, "w": w, "h": h,
                         "fill": fill, "stroke": stroke, "sw": sw, "r": r})

    def ellipse(self, cx, cy, rx, ry, fill="#FFFFFF", stroke="#000000", sw=2.0):
        self.ops.append({"op": "ellipse", "cx": cx, "cy": cy, "rx": rx, "ry": ry,
                         "fill": fill, "stroke": stroke, "sw": sw})

    def polygon(self, points, fill="#000000", stroke="", sw=1.0):
        self.ops.append({"op": "polygon", "points": points, "fill": fill,
                         "stroke": stroke, "sw": sw})

    def polyline(self, points, stroke="#000000", sw=2.0, dashed=False, dotted=False):
        self.ops.append({"op": "polyline", "points": points, "stroke": stroke,
                         "sw": sw, "dashed": bool(dashed), "dotted": bool(dotted)})

    def text(self, x, y, lines, size=32, fill="#111111", font_path="", bold=False,
             line_spacing=1.22, anchor="mm", italic=False):
        if isinstance(lines, str):
            lines = [lines]
        self.ops.append({"op": "text", "x": x, "y": y, "lines": list(lines),
                         "size": size, "fill": fill, "font": font_path,
                         "bold": bool(bold), "line_spacing": line_spacing,
                         "anchor": anchor, "italic": bool(italic)})

    # -- structure (SVG layers / named groups / metadata) ----------------
    def group(self, gid, **attrs):
        """Open a named SVG group (ignored by the raster backend)."""
        self.ops.append({"op": "group_start", "id": str(gid), "attrs": attrs})

    def end_group(self):
        self.ops.append({"op": "group_end"})

    def metadata(self, obj):
        self.ops.append({"op": "metadata", "obj": obj})

    # -- high level ------------------------------------------------------
    def arrow(self, points, color="#222222", sw=2.4, dashed=False, kind="arrow",
              head=12.0, head_ratio=2.6):
        """Draw a polyline with an arrow head.

        kind: arrow | inhibit | both | none | dashed
        """
        points = [(float(x), float(y)) for x, y in points]
        if not points:
            return
        dotted = False
        if kind == "dashed":
            dashed = True
            kind = "arrow"
        elif kind == "dotted":
            dotted = True
            kind = "arrow"
        if kind in ("none",):
            self.polyline(points, stroke=color, sw=sw, dashed=dashed)
            return
        # shorten the last segment so the shaft does not poke through the head
        (x1, y1), (x0, y0) = points[-1], points[-2] if len(points) > 1 else points[-1]
        ang = math.atan2(y1 - y0, x1 - x0)
        if kind == "inhibit":
            # T-bar
            bx = x1 - math.cos(ang) * 1.0
            by = y1 - math.sin(ang) * 1.0
            self.polyline(points[:-1] + [(bx, by)], stroke=color, sw=sw, dashed=dashed,
                          dotted=dotted)
            nx, ny = -math.sin(ang), math.cos(ang)
            bar = head * 0.75
            self.polyline([(bx + nx * bar, by + ny * bar),
                           (bx - nx * bar, by - ny * bar)],
                          stroke=color, sw=sw * 1.25, dashed=False)
            return
        # move the shaft end back by head*0.9
        ex = x1 - math.cos(ang) * head * 0.9
        ey = y1 - math.sin(ang) * head * 0.9
        self.polyline(points[:-1] + [(ex, ey)], stroke=color, sw=sw, dashed=dashed,
                      dotted=dotted)
        self._head(x1, y1, ang, color, head, head_ratio)
        if kind == "both":
            ax, ay = points[0]
            a2 = math.atan2(points[0][1] - points[1][1], points[0][0] - points[1][0])
            self._head(ax, ay, a2, color, head, head_ratio)

    def _head(self, tipx, tipy, ang, color, head, ratio):
        bx = tipx - math.cos(ang) * head
        by = tipy - math.sin(ang) * head
        nx, ny = -math.sin(ang), math.cos(ang)
        hw = head / ratio
        self.polygon([(tipx, tipy), (bx + nx * hw, by + ny * hw),
                      (bx - nx * hw, by - ny * hw)], fill=color)

    def scaled(self, factor):
        """Return a copy with every coordinate/font size multiplied (crisp hi-res)."""
        import copy
        out = Figure(int(round(self.width * factor)), int(round(self.height * factor)),
                     self.background)
        for op in self.ops:
            o = copy.deepcopy(op)
            k = o.get("op")
            if k == "rect":
                for key in ("x", "y", "w", "h", "r", "sw"):
                    if isinstance(o.get(key), (int, float)):
                        o[key] = o[key] * factor
            elif k == "ellipse":
                for key in ("cx", "cy", "rx", "ry", "sw"):
                    if isinstance(o.get(key), (int, float)):
                        o[key] = o[key] * factor
            elif k == "polygon":
                o["points"] = [(x * factor, y * factor) for x, y in o["points"]]
                if isinstance(o.get("sw"), (int, float)):
                    o["sw"] = o["sw"] * factor
            elif k == "polyline":
                o["points"] = [(x * factor, y * factor) for x, y in o["points"]]
                if isinstance(o.get("sw"), (int, float)):
                    o["sw"] = o["sw"] * factor
            elif k == "text":
                for key in ("x", "y", "size"):
                    if isinstance(o.get(key), (int, float)):
                        o[key] = o[key] * factor
            out.ops.append(o)
        return out

    # -- rendering -------------------------------------------------------
    def render_pil(self, path):
        from PIL import Image, ImageDraw, ImageFont

        scale = 1.0
        img = Image.new("RGB", (max(1, self.width), max(1, self.height)),
                        self.background)
        draw = ImageDraw.Draw(img)
        font_cache = {}

        def get_font(fpath, size):
            key = (fpath, int(size))
            if key in font_cache:
                return font_cache[key]
            if fpath and os.path.exists(fpath):
                try:
                    font_cache[key] = ImageFont.truetype(fpath, int(max(1, size)))
                    return font_cache[key]
                except Exception:
                    pass
            try:
                font_cache[key] = ImageFont.load_default()
            except Exception:
                font_cache[key] = None
            return font_cache[key]

        for op in self.ops:
            kind = op["op"]
            if kind in ("group_start", "group_end", "metadata"):
                continue
            if kind == "rect":
                x0, y0 = op["x"], op["y"]
                x1, y1 = x0 + op["w"], y0 + op["h"]
                if op.get("r", 0) > 0:
                    draw.rounded_rectangle([x0, y0, x1, y1], radius=op["r"],
                                           fill=op["fill"] or None,
                                           outline=op["stroke"] or None,
                                           width=int(round(op["sw"])))
                else:
                    draw.rectangle([x0, y0, x1, y1], fill=op["fill"] or None,
                                   outline=op["stroke"] or None,
                                   width=int(round(op["sw"])))
            elif kind == "ellipse":
                draw.ellipse([op["cx"] - op["rx"], op["cy"] - op["ry"],
                              op["cx"] + op["rx"], op["cy"] + op["ry"]],
                             fill=op["fill"] or None, outline=op["stroke"] or None,
                             width=int(round(op["sw"])))
            elif kind == "polygon":
                draw.polygon(op["points"], fill=op["fill"] or None,
                             outline=op["stroke"] or None)
            elif kind == "polyline":
                pts = [(float(x), float(y)) for x, y in op["points"]]
                if op.get("dotted"):
                    self._dashed_pil(draw, pts, op["stroke"], op["sw"], dash=3.0, gap=5.0)
                elif op.get("dashed"):
                    self._dashed_pil(draw, pts, op["stroke"], op["sw"])
                else:
                    draw.line(pts, fill=op["stroke"], width=int(round(op["sw"])),
                              joint="curve")
            elif kind == "text":
                self._text_pil(draw, op, get_font)
        img.save(path, format="PNG", optimize=False)
        return path

    @staticmethod
    def _dashed_pil(draw, pts, color, sw, dash=12.0, gap=9.0):
        for i in range(len(pts) - 1):
            (x0, y0), (x1, y1) = pts[i], pts[i + 1]
            dist = math.hypot(x1 - x0, y1 - y0)
            if dist <= 1e-6:
                continue
            ux, uy = (x1 - x0) / dist, (y1 - y0) / dist
            pos = 0.0
            while pos < dist:
                end = min(dist, pos + dash)
                draw.line([(x0 + ux * pos, y0 + uy * pos),
                           (x0 + ux * end, y0 + uy * end)],
                          fill=color, width=int(round(sw)))
                pos = end + gap

    @staticmethod
    def _text_pil(draw, op, get_font):
        lines = op["lines"] or [""]
        size = op["size"]
        spacing = op.get("line_spacing", 1.22) * size
        total_h = spacing * (len(lines) - 1)
        if op["anchor"] == "mm":
            y = op["y"] - total_h / 2.0
        elif op["anchor"] == "mt":
            y = op["y"] + size * 0.5
        elif op["anchor"] == "mb":
            y = op["y"] - total_h - size * 0.5
        else:
            y = op["y"] - total_h / 2.0
        anchor = {"mm": "mm", "mt": "mm", "mb": "mm",
                  "lm": "lm", "rm": "rm", "lt": "lm", "rt": "rm"}.get(op["anchor"], "mm")
        italic = bool(op.get("italic"))
        fpath = italic_font(op.get("font", "")) if italic else op.get("font", "")
        for ln in lines:
            font = get_font(fpath, size)
            if font is not None:
                try:
                    draw.text((op["x"], y), ln, font=font, fill=op["fill"], anchor=anchor)
                except Exception:
                    # anchor support can differ on old Pillow versions
                    tw = draw.textlength(ln, font=font)
                    draw.text((op["x"] - tw / 2.0, y - size / 2.0), ln, font=font,
                              fill=op["fill"])
            y += spacing

    def render_svg(self, path):
        def esc(s):
            return (str(s).replace("&", "&amp;").replace("<", "&lt;")
                    .replace(">", "&gt;").replace('"', "&quot;"))

        out = []
        out.append('<?xml version="1.0" encoding="UTF-8"?>')
        out.append('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
                   'viewBox="0 0 %d %d" font-family="Noto Sans CJK SC, Source Han Sans SC, '
                   'DejaVu Sans, Arial, sans-serif">'
                   % (self.width, self.height, self.width, self.height))
        out.append('<rect x="0" y="0" width="%d" height="%d" fill="%s"/>'
                   % (self.width, self.height, self.background))
        import json as _json
        for op in self.ops:
            kind = op["op"]
            if kind == "group_start":
                extra = ""
                for k, v in (op.get("attrs") or {}).items():
                    if v is None:
                        continue
                    extra += ' %s="%s"' % (k, esc(v))
                out.append('<g id="%s"%s>' % (esc(op["id"]), extra))
                continue
            if kind == "group_end":
                out.append("</g>")
                continue
            if kind == "metadata":
                out.append('<metadata id="diagram-provenance">%s</metadata>' % esc(
                    _json.dumps(op.get("obj") or {}, ensure_ascii=False)))
                continue
            if kind == "rect":
                out.append('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" rx="%.2f" '
                           'fill="%s" stroke="%s" stroke-width="%.2f"/>'
                           % (op["x"], op["y"], op["w"], op["h"], op.get("r", 0),
                              op["fill"] or "none", op["stroke"] or "none", op["sw"]))
            elif kind == "ellipse":
                out.append('<ellipse cx="%.2f" cy="%.2f" rx="%.2f" ry="%.2f" fill="%s" '
                           'stroke="%s" stroke-width="%.2f"/>'
                           % (op["cx"], op["cy"], op["rx"], op["ry"],
                              op["fill"] or "none", op["stroke"] or "none", op["sw"]))
            elif kind == "polygon":
                pts = " ".join("%.2f,%.2f" % (x, y) for x, y in op["points"])
                out.append('<polygon points="%s" fill="%s" stroke="%s" stroke-width="%.2f"/>'
                           % (pts, op["fill"] or "none", op["stroke"] or "none", op["sw"]))
            elif kind == "polyline":
                pts = " ".join("%.2f,%.2f" % (x, y) for x, y in op["points"])
                if op.get("dotted"):
                    dash = ' stroke-dasharray="3 6"'
                elif op.get("dashed"):
                    dash = ' stroke-dasharray="12 9"'
                else:
                    dash = ""
                out.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="%.2f" '
                           'stroke-linejoin="round" stroke-linecap="round"%s/>'
                           % (pts, op["stroke"], op["sw"], dash))
            elif kind == "text":
                lines = op["lines"] or [""]
                size = op["size"]
                spacing = op.get("line_spacing", 1.22) * size
                total_h = spacing * (len(lines) - 1)
                if op["anchor"] == "mm":
                    y0 = op["y"] - total_h / 2.0
                elif op["anchor"] == "mt":
                    y0 = op["y"] + size * 0.35
                elif op["anchor"] == "mb":
                    y0 = op["y"] - total_h - size * 0.35
                else:
                    y0 = op["y"] - total_h / 2.0
                ta = {"mm": "middle", "mt": "middle", "mb": "middle",
                      "lm": "start", "rm": "end", "lt": "start", "rt": "end"}.get(
                          op["anchor"], "middle")
                weight = "bold" if op["bold"] else "normal"
                istyle = ' font-style="italic"' if op.get("italic") else ""
                out.append('<text x="%.2f" y="%.2f" fill="%s" font-size="%.1f" '
                           'font-weight="%s" text-anchor="%s" dominant-baseline="central"%s>'
                           % (op["x"], y0, op["fill"], size, weight, ta, istyle))
                for i, ln in enumerate(lines):
                    dy = 0 if i == 0 else spacing
                    out.append('<tspan x="%.2f" dy="%.2f">%s</tspan>'
                               % (op["x"], dy, esc(ln)))
                out.append("</text>")
        out.append("</svg>")
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(out) + "\n")
        return path


def backend_report():
    """Return a dict describing what is available in this runtime."""
    report = {"python": sys.version.split()[0], "executable": sys.executable,
              "pillow": False, "numpy": False, "cairosvg": False,
              "font_cjk": "", "font_latin": "", "rasterizers": {}}
    try:
        from PIL import Image  # noqa: F401
        report["pillow"] = True
    except Exception:
        pass
    try:
        import numpy  # noqa: F401
        report["numpy"] = True
    except Exception:
        pass
    try:
        import cairosvg  # noqa: F401
        report["cairosvg"] = True
    except Exception:
        pass
    for exe in ("rsvg-convert", "inkscape", "magick", "convert", "chromium",
                "chromium-browser", "google-chrome", "tesseract", "fc-list"):
        if shutil.which(exe):
            report["rasterizers"][exe] = shutil.which(exe)
    report["font_cjk"] = find_font(cjk=True)
    report["font_latin"] = find_font(cjk=False)
    return report


def rasterize_svg(svg_path, png_path, fallback_pil=None):
    """Rasterise an SVG via whatever backend exists.  Returns (ok, backend)."""
    svg_path = str(svg_path)
    png_path = str(png_path)
    if shutil.which("rsvg-convert"):
        r = subprocess.run(["rsvg-convert", "-o", png_path, svg_path],
                           capture_output=True, text=True)
        if r.returncode == 0 and os.path.exists(png_path):
            return True, "rsvg-convert"
    if shutil.which("inkscape"):
        r = subprocess.run(["inkscape", svg_path, "--export-type=png",
                            "--export-filename=" + png_path],
                           capture_output=True, text=True)
        if r.returncode == 0 and os.path.exists(png_path):
            return True, "inkscape"
    if shutil.which("magick"):
        r = subprocess.run(["magick", svg_path, png_path], capture_output=True, text=True)
        if r.returncode == 0 and os.path.exists(png_path):
            return True, "magick"
    if shutil.which("convert"):
        r = subprocess.run(["convert", svg_path, png_path], capture_output=True, text=True)
        if r.returncode == 0 and os.path.exists(png_path):
            return True, "convert"
    try:
        import cairosvg
        cairosvg.svg2png(url=svg_path, write_to=png_path)
        if os.path.exists(png_path):
            return True, "cairosvg"
    except Exception:
        pass
    return False, ""


__all__ = [
    "read_json", "write_json", "sha256_file", "find_font", "has_cjk",
    "text_width", "wrap_text", "fit_text", "hex_mix", "hex_luma",
    "Figure", "backend_report", "rasterize_svg",
]


def export_svg_to_pdf(svg_path, pdf_path):
    """Vector PDF export through whatever converter exists. (ok, backend)."""
    svg_path, pdf_path = str(svg_path), str(pdf_path)
    if shutil.which("cairosvg"):
        r = subprocess.run(["cairosvg", svg_path, "-o", pdf_path],
                           capture_output=True, text=True)
        if r.returncode == 0 and os.path.exists(pdf_path):
            return True, "cairosvg-cli"
    try:
        import cairosvg  # type: ignore
        cairosvg.svg2pdf(url=svg_path, write_to=pdf_path)
        if os.path.exists(pdf_path):
            return True, "cairosvg"
    except Exception:
        pass
    if shutil.which("rsvg-convert"):
        r = subprocess.run(["rsvg-convert", "-f", "pdf", "-o", pdf_path, svg_path],
                           capture_output=True, text=True)
        if r.returncode == 0 and os.path.exists(pdf_path):
            return True, "rsvg-convert"
    if shutil.which("inkscape"):
        r = subprocess.run(["inkscape", svg_path, "--export-type=pdf",
                            "--export-filename=" + pdf_path],
                           capture_output=True, text=True)
        if r.returncode == 0 and os.path.exists(pdf_path):
            return True, "inkscape"
    return False, "none"


def export_png_to_pdf(png_path, pdf_path, dpi=300):
    """Raster PDF fallback: embed the rendered PNG at `dpi` (fonts pixel-embedded)."""
    try:
        from PIL import Image
        img = Image.open(png_path)
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGB")
        img.save(pdf_path, "PDF", resolution=float(dpi))
        return os.path.exists(pdf_path), "pillow-raster(%.0fdpi)" % dpi
    except Exception:
        return False, "none"
