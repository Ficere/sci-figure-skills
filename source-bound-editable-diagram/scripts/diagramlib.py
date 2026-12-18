#!/usr/bin/env python3
"""diagramlib.py — shared drawing primitives + SVG/Pillow backends for the
source-bound scientific diagram skill.

The scene is a plain list of primitives in absolute canvas coordinates:

  {"t": "rect",   "x","y","w","h","rx","fill","stroke","sw","dash"}
  {"t": "ellipse","cx","cy","rx","ry","fill","stroke","sw","dash"}
  {"t": "line",   "pts": [[x,y],...], "stroke","sw","dash"}
  {"t": "polygon","pts": [[x,y],...], "fill","stroke","sw"}
  {"t": "text",   "x","y","text","size","fill","anchor","weight","italic","font"}

Every primitive also carries "layer" (draw order / SVG layer id) and an
optional "gid" (SVG group id, e.g. one group per entity so it can be moved or
restyled in Inkscape/Illustrator).  Text is always real <text> in the SVG so it
stays editable and searchable.

No third-party dependency is required to emit SVG.  Pillow is only needed to
rasterize PNG/TIFF/PDF previews; without Pillow the module still writes SVG
and reports that rasterization is unavailable.
"""
from __future__ import annotations

import html
import json
import math
import os
import re
from pathlib import Path

DEFAULT_PALETTE = [
    "#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd",
    "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf",
]
INK = "#1a1a1a"
MUTED = "#4a4a4a"
BG = "#ffffff"

# Relation grammar: type -> (display label, colour, arrow style)
REL_STYLE = {
    "activates": {"label": "Activation", "color": "#1f7a3d", "style": "arrow"},
    "inhibits": {"label": "Inhibition", "color": "#c0392b", "style": "inhibit"},
    "binds": {"label": "Binding", "color": "#6a3d9a", "style": "arrow"},
    "phosphorylates": {"label": "Phosphorylation", "color": "#d35400", "style": "arrow"},
    "transports": {"label": "Transport", "color": "#2c7fb8", "style": "arrow"},
    "expresses": {"label": "Expression", "color": "#00838f", "style": "arrow"},
    "contains": {"label": "Contains", "color": "#555555", "style": "arrow"},
    "leads_to": {"label": "Leads to", "color": "#333333", "style": "arrow"},
    "associates": {"label": "Association", "color": "#7f7f7f", "style": "both"},
    "other": {"label": "Other", "color": "#333333", "style": "arrow"},
}
REL_ALIASES = {
    "activate": "activates", "activation": "activates", "promotes": "activates",
    "upregulates": "activates", "induces": "activates", "stimulates": "activates",
    "inhibit": "inhibits", "inhibition": "inhibits", "suppresses": "inhibits",
    "represses": "inhibits", "blocks": "inhibits", "downregulates": "inhibits",
    "bind": "binds", "binding": "binds", "interacts": "binds",
    "phosphorylate": "phosphorylates", "phosphorylation": "phosphorylates",
    "transport": "transports", "translocates": "transports", "imports": "transports",
    "exports": "transports", "express": "expresses", "expression": "expresses",
    "contains": "contains", "includes": "contains", "part_of": "contains",
    "lead_to": "leads_to", "causes": "leads_to", "associate": "associates",
}


def norm_rel_type(t: str) -> str:
    t = (t or "").strip().lower().replace("-", "_").replace(" ", "_")
    t = REL_ALIASES.get(t, t)
    return t if t in REL_STYLE else "other"


def rel_endpoints(r):
    """Relation endpoints: canonical keys are `from`/`to` (provenance lives in
    `source`).  Accept common aliases so hand-written models still validate."""
    s = r.get("from") or r.get("from_id") or r.get("source_entity") or r.get("src") or r.get("subject")
    t = r.get("to") or r.get("to_id") or r.get("target_entity") or r.get("dst") or r.get("object")
    return s, t


def rel_style(t: str) -> dict:
    return REL_STYLE[norm_rel_type(t)]


# ----------------------------------------------------------------------------
# Fonts
# ----------------------------------------------------------------------------
FONT_DIRS_REGULAR = [
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/Library/Fonts/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]
FONT_DIRS_BOLD = [
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
]
FONT_DIRS_ITALIC = [
    "/System/Library/Fonts/Supplemental/Arial Italic.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansOblique.ttf",
]
FONT_DIRS_CJK = [
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/arphic/uming.ttc",
]
CJK_RE = re.compile(r"[\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]")
GENERIC_FAMILY = "Arial, 'Helvetica Neue', Helvetica, 'DejaVu Sans', 'Noto Sans CJK SC', 'Microsoft YaHei', sans-serif"


def _first_existing(paths, env_key=None):
    if env_key and os.environ.get(env_key) and Path(os.environ[env_key]).exists():
        return os.environ[env_key]
    for p in paths:
        if Path(p).exists():
            return p
    return None


class FontBook:
    """Resolves regular/bold/italic/CJK font files once per run."""

    def __init__(self):
        self.regular = _first_existing(FONT_DIRS_REGULAR, "SCI_FIG_FONT")
        self.bold = _first_existing(FONT_DIRS_BOLD, "SCI_FIG_FONT_BOLD") or self.regular
        self.italic = _first_existing(FONT_DIRS_ITALIC, "SCI_FIG_FONT_ITALIC") or self.regular
        self.cjk = _first_existing(FONT_DIRS_CJK, "SCI_FIG_CJK_FONT")
        self._cache = {}
        self._has_pil = False
        try:
            from PIL import ImageFont  # noqa: F401
            self._has_pil = True
        except Exception:
            self._has_pil = False

    @property
    def has_pil(self):
        return self._has_pil

    def pick(self, weight="normal", italic=False, cjk=False):
        if cjk and self.cjk:
            return self.cjk
        if italic and self.italic:
            return self.italic
        if weight == "bold" and self.bold:
            return self.bold
        return self.regular

    def cjk_for(self, text):
        return bool(CJK_RE.search(text or "")) and self.cjk

    def pil_font(self, path, size):
        from PIL import ImageFont
        key = (path, int(round(size)))
        if key not in self._cache:
            self._cache[key] = ImageFont.truetype(path, int(round(size)))
        return self._cache[key]

    def measure(self, text, size, weight="normal", italic=False, cjk=False):
        """Return text width in px. Uses Pillow when available, else estimate."""
        if not text:
            return 0.0
        path = self.pick(weight, italic, cjk)
        if self._has_pil and path:
            try:
                return float(self.pil_font(path, size).getlength(text))
            except Exception:
                pass
        # fallback estimate: CJK ~1.0em, latin ~0.56em
        w = 0.0
        for ch in text:
            w += size * (1.0 if CJK_RE.match(ch) else 0.56)
        return w


def wrap_text(text, fb: FontBook, size, max_width, weight="normal", italic=False):
    """Word-aware wrap that also breaks CJK text at character boundaries."""
    if text is None:
        return [""]
    out = []
    for para in str(text).split("\n"):
        if not para.strip():
            out.append("")
            continue
        # tokens: latin words (with punctuation), single CJK chars, whitespace
        tokens = re.findall(
            r"[A-Za-z0-9\u00b5\u03b1-\u03c9\u0391-\u03a9][A-Za-z0-9\u00b5\u03b1-\u03c9\u0391-\u03a9\-_+./%=()\[\],:;']*|\s+|.",
            para,
        )
        line = ""
        for tok in tokens:
            if tok.isspace():
                if line and not line.endswith(" "):
                    if fb.measure((line + " ").rstrip(), size, weight, italic) <= max_width:
                        line += " "
                continue
            cand = line + tok
            if fb.measure(cand.rstrip(), size, weight, italic) <= max_width:
                line = cand
                continue
            if line.strip():
                out.append(line.rstrip())
                line = ""
            if fb.measure(tok, size, weight, italic) <= max_width:
                line = tok
            else:
                piece = ""
                for ch in tok:
                    if piece and fb.measure(piece + ch, size, weight, italic) > max_width:
                        out.append(piece)
                        piece = ""
                    piece += ch
                line = piece
        if line.strip():
            out.append(line.rstrip())
    while out and out[-1] == "":
        out.pop()
    return out or [""]


# ----------------------------------------------------------------------------
# Scene
# ----------------------------------------------------------------------------
class Scene:
    def __init__(self, width, height, title=None, font_book=None, meta=None):
        self.width = int(round(width))
        self.height = int(round(height))
        self.background = BG
        self.prims = []          # list of primitives (has layer/gid)
        self.title = title
        self.font_book = font_book or FontBook()
        self.meta = meta or {}
        self.layers_order = []   # first-seen order

    # -- low level ---------------------------------------------------------
    def add(self, prim, layer="content", gid=None):
        prim = dict(prim)
        prim["layer"] = layer
        if gid:
            prim["gid"] = gid
        if layer not in self.layers_order:
            self.layers_order.append(layer)
        self.prims.append(prim)
        return prim

    # -- primitives --------------------------------------------------------
    def rect(self, x, y, w, h, fill=None, stroke=None, sw=1.5, rx=0, dash=None,
             layer="content", gid=None):
        return self.add({"t": "rect", "x": x, "y": y, "w": w, "h": h, "rx": rx,
                         "fill": fill, "stroke": stroke, "sw": sw, "dash": dash}, layer, gid)

    def ellipse(self, cx, cy, rx, ry, fill=None, stroke=None, sw=1.5, dash=None,
                layer="content", gid=None):
        return self.add({"t": "ellipse", "cx": cx, "cy": cy, "rx": rx, "ry": ry,
                         "fill": fill, "stroke": stroke, "sw": sw, "dash": dash}, layer, gid)

    def line(self, pts, stroke=INK, sw=2.0, dash=None, layer="content", gid=None):
        return self.add({"t": "line", "pts": [[float(x), float(y)] for x, y in pts],
                         "stroke": stroke, "sw": sw, "dash": dash}, layer, gid)

    def polygon(self, pts, fill=INK, stroke=None, sw=1.0, layer="content", gid=None):
        return self.add({"t": "polygon", "pts": [[float(x), float(y)] for x, y in pts],
                         "fill": fill, "stroke": stroke, "sw": sw}, layer, gid)

    def text(self, x, y, text, size=22, fill=INK, anchor="start", weight="normal",
             italic=False, layer="content", gid=None, role=None, font=None):
        prim = {"t": "text", "x": float(x), "y": float(y), "text": str(text),
                "size": float(size), "fill": fill, "anchor": anchor,
                "weight": weight, "italic": bool(italic)}
        if role:
            prim["role"] = role
        if font:
            prim["font"] = font
        return self.add(prim, layer, gid)

    # -- convenience -------------------------------------------------------
    def arrowhead(self, tip, direction, color=INK, size=14, layer="relations", gid=None):
        dx, dy = direction
        n = math.hypot(dx, dy) or 1.0
        dx, dy = dx / n, dy / n
        px, py = -dy, dx
        bx, by = tip[0] - dx * size, tip[1] - dy * size
        half = size * 0.48
        self.polygon([(tip[0], tip[1]), (bx + px * half, by + py * half),
                      (bx - px * half, by - py * half)], fill=color, layer=layer, gid=gid)

    def tbar(self, tip, direction, color=INK, size=15, sw=3.0, layer="relations", gid=None):
        dx, dy = direction
        n = math.hypot(dx, dy) or 1.0
        dx, dy = dx / n, dy / n
        px, py = -dy, dx
        bx, by = tip[0] - dx * 3.0, tip[1] - dy * 3.0
        self.line([(bx + px * size, by + py * size), (bx - px * size, by - py * size)],
                  stroke=color, sw=sw, layer=layer, gid=gid)

    def dashed_line(self, p0, p1, color=INK, sw=2.0, dash=(9, 6), layer="content", gid=None):
        self.line([p0, p1], stroke=color, sw=sw, dash=list(dash), layer=layer, gid=gid)

    # -- backend: SVG ------------------------------------------------------
    def to_svg(self):
        def esc(s):
            return html.escape(str(s), quote=True)

        def num(v):
            return f"{v:.2f}".rstrip("0").rstrip(".")

        def fmt_pts(pts):
            return " ".join(f"{num(x)},{num(y)}" for x, y in pts)

        lines = []
        lines.append('<?xml version="1.0" encoding="UTF-8"?>')
        lines.append(
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{self.width}" height="{self.height}" '
            f'viewBox="0 0 {self.width} {self.height}" '
            f'font-family="{esc(GENERIC_FAMILY)}">')
        lines.append("<title>%s</title>" % esc(self.title or self.meta.get("figure_id") or "figure"))
        lines.append("<metadata>%s</metadata>" % esc(json.dumps(self.meta, ensure_ascii=False)))
        lines.append(f'<rect x="0" y="0" width="{self.width}" height="{self.height}" fill="{esc(self.background)}"/>')

        order = {name: i for i, name in enumerate(self.layers_order)}
        prims = sorted(self.prims, key=lambda p: order.get(p.get("layer"), 999))
        cur_layer = None
        cur_gid = None
        for p in prims:
            layer = p.get("layer", "content")
            gid = p.get("gid")
            if layer != cur_layer:
                if cur_gid is not None:
                    lines.append("</g>")
                    cur_gid = None
                if cur_layer is not None:
                    lines.append("</g>")
                lines.append(f'<g id="layer-{esc(layer)}" data-layer="{esc(layer)}" '
                             f'insensitive="false">')
                cur_layer = layer
            if gid != cur_gid:
                if cur_gid is not None:
                    lines.append("</g>")
                if gid is not None:
                    cls = "element"
                    lines.append(f'<g id="{esc(gid)}" class="{cls}" data-gid="{esc(gid)}">')
                cur_gid = gid
            t = p["t"]
            if t == "rect":
                dash = f' stroke-dasharray="{",".join(num(v) for v in p["dash"])}"' if p.get("dash") else ""
                lines.append(
                    f'<rect x="{num(p["x"])}" y="{num(p["y"])}" width="{num(p["w"])}" height="{num(p["h"])}" '
                    f'rx="{num(p.get("rx", 0))}" fill="{p.get("fill") or "none"}" '
                    f'stroke="{p.get("stroke") or "none"}" stroke-width="{num(p.get("sw", 1.5))}"{dash}/>')
            elif t == "ellipse":
                dash = f' stroke-dasharray="{",".join(num(v) for v in p["dash"])}"' if p.get("dash") else ""
                lines.append(
                    f'<ellipse cx="{num(p["cx"])}" cy="{num(p["cy"])}" rx="{num(p["rx"])}" ry="{num(p["ry"])}" '
                    f'fill="{p.get("fill") or "none"}" stroke="{p.get("stroke") or "none"}" '
                    f'stroke-width="{num(p.get("sw", 1.5))}"{dash}/>')
            elif t == "line":
                dash = f' stroke-dasharray="{",".join(num(v) for v in p["dash"])}"' if p.get("dash") else ""
                lines.append(
                    f'<polyline points="{fmt_pts(p["pts"])}" fill="none" stroke="{p.get("stroke", INK)}" '
                    f'stroke-width="{num(p.get("sw", 2))}" stroke-linejoin="round" '
                    f'stroke-linecap="round"{dash}/>')
            elif t == "polygon":
                lines.append(
                    f'<polygon points="{fmt_pts(p["pts"])}" fill="{p.get("fill", INK)}" '
                    f'stroke="{p.get("stroke") or "none"}" stroke-width="{num(p.get("sw", 1))}"/>')
            elif t == "text":
                anchor = {"start": "start", "middle": "middle", "end": "end"}.get(p.get("anchor"), "start")
                style = []
                if p.get("weight") == "bold":
                    style.append("font-weight:bold")
                if p.get("italic"):
                    style.append("font-style:italic")
                attrs = f' data-role="{esc(p["role"])}"' if p.get("role") else ""
                if p.get("font"):
                    attrs += f' font-family="{esc(p["font"])}"'
                lines.append(
                    f'<text x="{num(p["x"])}" y="{num(p["y"])}" font-size="{num(p["size"])}" '
                    f'fill="{p.get("fill", INK)}" text-anchor="{anchor}"'
                    + (f' style="{";".join(style)}"' if style else "")
                    + attrs + f'>{esc(p["text"])}</text>')
        if cur_gid is not None:
            lines.append("</g>")
        if cur_layer is not None:
            lines.append("</g>")
        lines.append("</svg>")
        return "\n".join(lines) + "\n"

    # -- backend: Pillow ---------------------------------------------------
    def to_image(self, scale=2):
        if not self.font_book.has_pil:
            raise RuntimeError("Pillow is not available; cannot rasterize PNG. Use SVG output or install Pillow.")
        from PIL import Image, ImageDraw
        S = max(1, int(scale))
        img = Image.new("RGB", (self.width * S, self.height * S), self.background)
        draw = ImageDraw.Draw(img)
        fb = self.font_book

        def sc(v):
            return v * S

        def col(c):
            return c if (c and c != "none") else None

        for p in self.prims:
            t = p["t"]
            try:
                if t == "rect":
                    box = [sc(p["x"]), sc(p["y"]), sc(p["x"] + p["w"]), sc(p["y"] + p["h"])]
                    rx = sc(p.get("rx", 0))
                    fill = col(p.get("fill"))
                    stroke = col(p.get("stroke"))
                    sw = max(0, int(round(sc(p.get("sw", 1.5)))))
                    if p.get("dash") and stroke:
                        if fill:
                            draw.rounded_rectangle(box, radius=rx, fill=fill)
                        _draw_dashed_polyline(draw, [(box[0], box[1]), (box[2], box[1]), (box[2], box[3]),
                                                     (box[0], box[3]), (box[0], box[1])],
                                              stroke, sw, p["dash"], S)
                    else:
                        if rx > 0:
                            draw.rounded_rectangle(box, radius=rx, fill=fill, outline=stroke, width=sw)
                        else:
                            draw.rectangle(box, fill=fill, outline=stroke, width=sw)
                elif t == "ellipse":
                    box = [sc(p["cx"] - p["rx"]), sc(p["cy"] - p["ry"]),
                           sc(p["cx"] + p["rx"]), sc(p["cy"] + p["ry"])]
                    draw.ellipse(box, fill=col(p.get("fill")), outline=col(p.get("stroke")),
                                 width=max(0, int(round(sc(p.get("sw", 1.5))))))
                elif t == "line":
                    pts = [(sc(x), sc(y)) for x, y in p["pts"]]
                    sw = max(1, int(round(sc(p.get("sw", 2)))))
                    if p.get("dash"):
                        _draw_dashed_polyline(draw, pts, p.get("stroke", INK), sw, p["dash"], S)
                    else:
                        draw.line(pts, fill=p.get("stroke", INK), width=sw, joint="curve")
                elif t == "polygon":
                    pts = [(sc(x), sc(y)) for x, y in p["pts"]]
                    draw.polygon(pts, fill=col(p.get("fill")) or INK,
                                 outline=col(p.get("stroke")))
                elif t == "text":
                    size = p["size"]
                    path = p.get("font") or fb.pick(p.get("weight", "normal"),
                                                    bool(p.get("italic")),
                                                    cjk=fb.cjk_for(p["text"]))
                    if not path:
                        raise RuntimeError("no font file available")
                    font = fb.pil_font(path, sc(size))
                    anchor = {"start": "ls", "middle": "ms", "end": "rs"}.get(p.get("anchor"), "ls")
                    # PIL top-anchored text positions differ slightly; baseline anchors are stable
                    try:
                        draw.text((sc(p["x"]), sc(p["y"])), p["text"], font=font,
                                  fill=p.get("fill", INK), anchor=anchor)
                    except Exception:
                        draw.text((sc(p["x"]), sc(p["y"])), p["text"], font=font,
                                  fill=p.get("fill", INK))
            except Exception as exc:  # keep going: one bad primitive should not blank the figure
                print(f"[diagramlib] primitive skipped ({t}): {exc}", flush=True)
        return img.resize((self.width, self.height), Image.LANCZOS)


def _draw_dashed_polyline(draw, pts, color, width, dash, S):
    on, off = dash[0] * S, dash[1] * S
    period = on + off
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        length = math.hypot(x1 - x0, y1 - y0)
        if length <= 0:
            continue
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        pos = 0.0
        while pos < length:
            end = min(pos + on, length)
            draw.line([(x0 + ux * pos, y0 + uy * pos), (x0 + ux * end, y0 + uy * end)],
                      fill=color, width=width)
            pos += period


# ----------------------------------------------------------------------------
# Colour helpers
# ----------------------------------------------------------------------------
def hex_to_rgb(h):
    h = (h or "#000000").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return (0, 0, 0)


def rgb_to_hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v)))) for v in rgb)


def blend(c1, c2, amount):
    a, b = hex_to_rgb(c1), hex_to_rgb(c2)
    return rgb_to_hex(tuple(a[i] * (1 - amount) + b[i] * amount for i in range(3)))


def tint(color, amount=0.86, base="#ffffff"):
    return blend(color, base, amount)


def is_hex(s):
    return bool(re.fullmatch(r"#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}", (s or "").strip()))


def nice_ticks(vmin, vmax, target=5):
    if vmin == vmax:
        vmax = vmin + 1 if vmin == 0 else vmin * 1.1
    span = vmax - vmin
    raw = span / max(1, target)
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    for m in (1, 2, 2.5, 5, 10):
        step = m * mag
        if span / step <= target + 1.5:
            break
    lo = math.floor(vmin / step) * step
    hi = math.ceil(vmax / step) * step
    ticks = []
    v = lo
    guard = 0
    while v <= hi + step * 0.001 and guard < 50:
        ticks.append(round(v, 10))
        v += step
        guard += 1
    return ticks


def fmt_tick(v):
    if abs(v) >= 1000:
        return f"{v:,.0f}"
    if abs(v - round(v)) < 1e-9:
        return f"{int(round(v))}"
    return f"{v:.6g}"


def estimate_text_width(text, size):
    return sum(size * (0.58 if ord(c) < 128 else 1.0) for c in str(text))


# ----------------------------------------------------------------------------
# Input provenance helpers (shared by validate_canonical.py and finalize.py)
# ----------------------------------------------------------------------------
TEXT_EXTS = {".md", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml", ".rst",
             ".tex", ".xml", ".html", ".py", ".svg", ".js", ".css"}


def file_sha256(path, n=None):
    import hashlib
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    except Exception:
        return ""
    d = h.hexdigest()
    return d if n is None else d[:n]


def normalize_ws(s):
    return re.sub(r"\s+", " ", s or "").strip()


def resolve_input_file(name, input_dir):
    """Resolve a file mentioned in source provenance against the input root."""
    if not name:
        return None
    name = str(name).strip()
    root = Path(input_dir)
    cands = []
    p = Path(name)
    if p.is_absolute():
        cands.append(p)
    else:
        cands += [root / name, root.parent / name]
    for c in cands:
        try:
            if c.exists() and c.is_file():
                return c
        except OSError:
            pass
    base = Path(name).name
    if base:
        try:
            for hit in root.rglob(base):
                if hit.is_file():
                    return hit
        except OSError:
            pass
    return None


def verify_source(source, input_dir):
    """Check a canonical source object against the input directory.

    status:
      verified        text source + quote found (whitespace-normalised)
      quote_mismatch  text source but quote not found        -> validator ERROR
      missing_file    source.file named but not resolvable   -> validator ERROR
      unverified      file exists but is binary / no quote   -> warning only
      missing         no source object / empty               -> warning only
      note_only       source carries only a note/quote (gold standard / task) -> ok
    """
    if not isinstance(source, dict) or not source:
        return {"status": "missing", "detail": "no source object"}
    file = source.get("file") or source.get("path") or source.get("source_file")
    quote = source.get("quote") or source.get("evidence_quote") or source.get("evidence")
    note = source.get("note") or source.get("gold_standard") or source.get("type")
    if not file:
        if note or quote:
            return {"status": "note_only", "detail": "note/quote without file (e.g. gold standard or task requirement)"}
        return {"status": "missing", "detail": "no file/note"}
    path = resolve_input_file(file, input_dir)
    if not path:
        return {"status": "missing_file", "detail": f"source file not found under input: {file}"}
    ext = path.suffix.lower()
    if ext not in TEXT_EXTS:
        return {"status": "unverified", "detail": f"binary source ({ext}); quote not machine-verifiable",
                "resolved": str(path), "sha256": file_sha256(path, 16)}
    if not quote:
        status = "unverified"
        detail = "no quote supplied for text source"
        if ext in (".csv", ".tsv"):
            status, detail = "unverified", "data table referenced (values bound by data_file)"
        return {"status": status, "detail": detail, "resolved": str(path), "sha256": file_sha256(path, 16)}
    txt = normalize_ws(read_text(path) or "")
    if normalize_ws(quote) in txt:
        return {"status": "verified", "detail": "quote found", "resolved": str(path),
                "sha256": file_sha256(path, 16), "line": find_line(path, quote)}
    return {"status": "quote_mismatch", "detail": "quote not found in source file",
            "resolved": str(path), "sha256": file_sha256(path, 16)}


def read_text(path, limit=4_000_000):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read(limit)
    except Exception:
        return None


def find_line(path, quote):
    txt = read_text(path)
    if txt is None:
        return None
    q = normalize_ws(quote)
    for i, line in enumerate(txt.splitlines(), 1):
        if q and q in normalize_ws(line):
            return i
    return None


def load_table(chart, data_dir):
    """Load a chart's rows from inline `data` or a CSV/TSV file.

    Returns (rows, source_path_or_None, error_or_None).
    """
    import csv as _csv
    data = chart.get("data")
    if isinstance(data, dict):
        cols = list(data.keys())
        n = max((len(v) if isinstance(v, list) else 0) for v in data.values()) if cols else 0
        rows = []
        for i in range(n):
            rows.append({c: (data[c][i] if isinstance(data[c], list) and i < len(data[c]) else None) for c in cols})
        return rows, None, None
    if isinstance(data, list):
        rows = [dict(r) for r in data if isinstance(r, dict)]
        return rows, None, None
    fname = chart.get("data_file") or (chart.get("source") or {}).get("file")
    if not fname:
        return [], None, "chart has neither inline data nor data_file"
    path = resolve_input_file(fname, data_dir)
    if not path:
        return [], None, f"data file not found: {fname}"
    try:
        txt = read_text(path) or ""
        txt = txt.lstrip("\ufeff")
        delim = "\t" if (path.suffix.lower() == ".tsv" or ("\t" in txt.splitlines()[0] if txt.splitlines() else False)) else ","
        reader = _csv.DictReader(txt.splitlines(), delimiter=delim)
        rows = []
        for row in reader:
            clean = {}
            for k, v in row.items():
                if k is None:
                    continue
                clean[str(k).strip()] = (v.strip() if isinstance(v, str) else v)
            rows.append(clean)
        return rows, str(path), None
    except Exception as exc:
        return [], str(path), f"failed to parse data file: {exc}"


def to_number(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", "").replace("%", "")
    if not s or s.lower() in {"na", "n/a", "nan", "none", "null", "-", "—", "n.d.", "nd"}:
        return None
    try:
        return float(s)
    except ValueError:
        return None
