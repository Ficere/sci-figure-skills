#!/usr/bin/env python3
"""Small SVG model helpers shared by the G01 skill scripts (stdlib only).

Covers what generated scientific figures typically use: namespaced SVG, inline
<style> class rules, presentation attributes, transforms, common shapes, text,
paths, gradients, <use>. It is NOT a browser: clip paths, filters, patterns,
foreignObject and full CSS cascade are not interpreted (reported as limitations).
"""
from __future__ import annotations

import copy
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
INKSCAPE_NS = "http://www.inkscape.org/namespaces/inkscape"
SODIPODI_NS = "http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"
for prefix, uri in (("", SVG_NS), ("xlink", XLINK_NS),
                    ("inkscape", INKSCAPE_NS), ("sodipodi", SODIPODI_NS)):
    try:
        ET.register_namespace(prefix, uri)
    except Exception:  # noqa: BLE001
        pass

NAMED_COLORS = {
    "black": "#000000", "white": "#ffffff", "red": "#ff0000", "green": "#008000",
    "blue": "#0000ff", "yellow": "#ffff00", "cyan": "#00ffff", "magenta": "#ff00ff",
    "gray": "#808080", "grey": "#808080", "orange": "#ffa500", "purple": "#800080",
    "brown": "#a52a2a", "pink": "#ffc0cb", "navy": "#000080", "teal": "#008080",
    "silver": "#c0c0c0", "maroon": "#800000", "olive": "#808000", "lime": "#00ff00",
    "aqua": "#00ffff", "fuchsia": "#ff00ff", "lightgray": "#d3d3d3",
    "lightgrey": "#d3d3d3", "darkgray": "#a9a9a9", "darkgrey": "#a9a9a9",
}
PRESENTATION_ATTRS = ("fill", "stroke", "stroke-width", "font-family", "font-size",
                      "font-weight", "font-style", "text-anchor", "opacity",
                      "fill-opacity", "stroke-opacity", "stroke-dasharray", "stroke-linecap",
                      "stroke-linejoin", "visibility", "display")
SHAPE_TAGS = {"rect", "circle", "ellipse", "line", "polyline", "polygon", "path", "text", "image", "use"}


def local(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def parse_svg(path: str | Path) -> tuple[ET.Element, dict]:
    p = Path(path)
    text = p.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"^\s*<\?xml[^>]*\?>", "", text)
    text = re.sub(r"<!DOCTYPE[^>]*>", "", text)
    root = ET.fromstring(text)
    meta = {"has_xml_decl": "<?xml" in p.read_text(encoding="utf-8", errors="replace")[:200]}
    return root, meta


def write_svg(root: ET.Element, path: str | Path, xml_decl=True) -> None:
    ET.indent(root, space="  ")
    body = ET.tostring(root, encoding="unicode")
    text = ('<?xml version="1.0" encoding="UTF-8"?>\n' if xml_decl else "") + body + "\n"
    Path(path).write_text(text, encoding="utf-8")


def get_attr(el: ET.Element, name: str, default=None):
    if name in el.attrib:
        return el.attrib[name]
    for k, v in el.attrib.items():
        if k.endswith("}" + name) or k == name:
            return v
    return default


def set_attr(el: ET.Element, name: str, value) -> None:
    if value is None:
        for k in [k for k in el.attrib if k.endswith("}" + name) or k == name]:
            del el.attrib[k]
        return
    if name in el.attrib:
        el.attrib[name] = str(value)
        return
    for k in el.attrib:
        if k.endswith("}" + name):
            el.attrib[k] = str(value)
            return
    el.attrib[name] = str(value)


def walk(el: ET.Element, skip_defs=True):
    """Depth-first walk, optionally skipping defs/clipPath/mask/pattern content."""
    tag = local(el.tag)
    if skip_defs and tag in ("defs", "clipPath", "mask", "pattern", "symbol", "marker"):
        return
    yield el
    for child in list(el):
        yield from walk(child, skip_defs=skip_defs)


def parse_css(root: ET.Element) -> list[tuple[str, dict]]:
    rules = []
    for el in root.iter():
        if local(el.tag) != "style":
            continue
        css = (el.text or "")
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
            sel = m.group(1).strip()
            decls = {}
            for d in m.group(2).split(";"):
                if ":" in d:
                    k, v = d.split(":", 1)
                    decls[k.strip()] = v.strip()
            for s in sel.split(","):
                rules.append((s.strip(), decls))
    return rules


def _selector_matches(sel: str, el: ET.Element) -> bool:
    tag = local(el.tag)
    if sel == "*" or sel == tag:
        return True
    if sel.startswith("."):
        cls = (get_attr(el, "class") or "").split()
        return sel[1:] in cls
    if sel.startswith("#"):
        return get_attr(el, "id") == sel[1:]
    m = re.match(r"^([a-zA-Z]+)\.([\w-]+)$", sel)
    if m:
        return tag == m.group(1) and m.group(2) in (get_attr(el, "class") or "").split()
    return False


def style_dict(el: ET.Element, css_rules: list[tuple[str, dict]] | None = None) -> dict:
    """Resolve inline declarations for one element: presentation attrs < class CSS < style attr."""
    d: dict[str, str] = {}
    for a in PRESENTATION_ATTRS:
        v = get_attr(el, a)
        if v is not None:
            d[a] = v
    for sel, decls in (css_rules or []):
        if _selector_matches(sel, el):
            for k, v in decls.items():
                if k in PRESENTATION_ATTRS or k in ("fill", "stroke"):
                    d[k] = v
    st = get_attr(el, "style")
    if st:
        for part in st.split(";"):
            if ":" in part:
                k, v = part.split(":", 1)
                d[k.strip()] = v.strip()
    return d


def normalize_color(v, default=None):
    """Return canonical lowercase #rrggbb, or None for none/url()/inherit/unknown."""
    if v is None:
        return default
    s = str(v).strip().lower()
    if s in ("", "none", "transparent", "inherit", "currentcolor", "url()"):
        return None
    if s.startswith("url("):
        return None
    if s.startswith("#"):
        h = s[1:]
        if len(h) == 3 and re.fullmatch(r"[0-9a-f]{3}", h):
            h = "".join(c * 2 for c in h)
        if re.fullmatch(r"[0-9a-f]{6}", h):
            return "#" + h
        return None
    m = re.match(r"rgba?\(\s*([\d.]+%?)\s*[, ]\s*([\d.]+%?)\s*[, ]\s*([\d.]+%?)(?:\s*[,/]\s*[\d.]+%?)?\s*\)", s)
    if m:
        vals = []
        for g in m.groups():
            if g.endswith("%"):
                vals.append(round(float(g[:-1]) * 255 / 100))
            else:
                vals.append(round(float(g)))
        return "#%02x%02x%02x" % tuple(max(0, min(255, v)) for v in vals)
    if s in NAMED_COLORS:
        return NAMED_COLORS[s]
    return None


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_to_hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(c)))) for c in rgb)


def color_distance(a: str, b: str) -> float:
    """Weighted RGB distance (redmean approximation), 0..~765."""
    ra, ga, ba = hex_to_rgb(a)
    rb, gb, bb = hex_to_rgb(b)
    rmean = (ra + rb) / 2
    dr, dg, db = ra - rb, ga - gb, ba - bb
    return math.sqrt((2 + rmean / 256) * dr * dr + 4 * dg * dg + (2 + (255 - rmean) / 256) * db * db)


def numeric(v, default=None):
    if v is None:
        return default
    m = re.match(r"^\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s*(px|pt|mm|cm|in|%)?\s*$", str(v))
    if not m:
        return default
    x = float(m.group(1))
    unit = m.group(2) or ""
    if unit == "%":
        return x
    if unit == "pt":
        return x * 1.333
    if unit == "mm":
        return x * 3.7795
    if unit == "cm":
        return x * 37.795
    if unit == "in":
        return x * 96.0
    return x


def canvas_size(root: ET.Element) -> dict:
    vb = (get_attr(root, "viewBox") or "").replace(",", " ").split()
    if len(vb) == 4:
        try:
            x, y, w, h = [float(t) for t in vb]
            return {"x": x, "y": y, "width": w, "height": h, "source": "viewBox",
                    "width_attr": get_attr(root, "width"), "height_attr": get_attr(root, "height")}
        except ValueError:
            pass
    w = numeric(get_attr(root, "width"))
    h = numeric(get_attr(root, "height"))
    if w and h:
        return {"x": 0.0, "y": 0.0, "width": w, "height": h, "source": "width/height",
                "width_attr": get_attr(root, "width"), "height_attr": get_attr(root, "height")}
    return {"x": 0.0, "y": 0.0, "width": 800.0, "height": 600.0, "source": "default",
            "width_attr": get_attr(root, "width"), "height_attr": get_attr(root, "height")}


# ---------------- transforms ----------------
IDENT = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def mat_mul(m1, m2):
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + c1 * b2, b1 * a2 + d1 * b2,
            a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1, b1 * e2 + d1 * f2 + f1)


def apply_mat(m, x, y):
    a, b, c, d, e, f = m
    return a * x + c * y + e, b * x + d * y + f


def parse_transform(s: str | None):
    m = IDENT
    if not s:
        return m
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", s):
        nums = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", args)]
        if name == "translate":
            tx = nums[0] if nums else 0
            ty = nums[1] if len(nums) > 1 else 0
            m = mat_mul(m, (1, 0, 0, 1, tx, ty))
        elif name == "scale":
            sx = nums[0] if nums else 1
            sy = nums[1] if len(nums) > 1 else sx
            m = mat_mul(m, (sx, 0, 0, sy, 0, 0))
        elif name == "rotate":
            ang = math.radians(nums[0] if nums else 0)
            cos, sin = math.cos(ang), math.sin(ang)
            if len(nums) >= 3:
                cx, cy = nums[1], nums[2]
                m = mat_mul(m, (1, 0, 0, 1, cx, cy))
                m = mat_mul(m, (cos, sin, -sin, cos, 0, 0))
                m = mat_mul(m, (1, 0, 0, 1, -cx, -cy))
            else:
                m = mat_mul(m, (cos, sin, -sin, cos, 0, 0))
        elif name == "matrix" and len(nums) >= 6:
            m = mat_mul(m, tuple(nums[:6]))
        elif name == "skewX":
            m = mat_mul(m, (1, 0, math.tan(math.radians(nums[0])), 1, 0, 0))
        elif name == "skewY":
            m = mat_mul(m, (1, math.tan(math.radians(nums[0])), 0, 1, 0, 0))
    return m


def element_transform(el: ET.Element):
    return parse_transform(get_attr(el, "transform"))


# ---------------- path flattening ----------------
PATH_TOKEN_RE = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")


def flatten_path(d: str, steps: int = 10) -> list[tuple[float, float]]:
    """Approximate an SVG path as a polyline (curves sampled, arcs as chord)."""
    toks = PATH_TOKEN_RE.findall(d or "")
    pts: list[tuple[float, float]] = []
    i = 0
    cmd = None
    cur = (0.0, 0.0)
    start = (0.0, 0.0)
    last_ctrl = None

    def num():
        nonlocal i
        v = float(toks[i]); i += 1
        return v

    while i < len(toks):
        t = toks[i]
        if re.match(r"^[A-Za-z]$", t):
            cmd = t
            i += 1
        if cmd is None:
            break
        rel = cmd.islower()
        c = cmd.upper()
        if c == "Z":
            pts.append(start); cur = start; cmd = None; last_ctrl = None
            continue
        try:
            if c == "M":
                x, y = num(), num()
                if rel: x, y = cur[0] + x, cur[1] + y
                cur = (x, y); start = cur; pts.append(cur); cmd = "l" if rel else "L"
            elif c == "L":
                x, y = num(), num()
                if rel: x, y = cur[0] + x, cur[1] + y
                cur = (x, y); pts.append(cur)
            elif c == "H":
                x = num()
                if rel: x = cur[0] + x
                cur = (x, cur[1]); pts.append(cur)
            elif c == "V":
                y = num()
                if rel: y = cur[1] + y
                cur = (cur[0], y); pts.append(cur)
            elif c in ("C", "S"):
                if c == "C":
                    x1, y1, x2, y2, x, y = [num() for _ in range(6)]
                    if rel:
                        x1, y1, x2, y2, x, y = cur[0]+x1, cur[1]+y1, cur[0]+x2, cur[1]+y2, cur[0]+x, cur[1]+y
                else:
                    x2, y2, x, y = [num() for _ in range(4)]
                    if rel:
                        x2, y2, x, y = cur[0]+x2, cur[1]+y2, cur[0]+x, cur[1]+y
                    x1, y1 = (2*cur[0]-last_ctrl[0], 2*cur[1]-last_ctrl[1]) if last_ctrl else cur
                p0 = cur
                for k in range(1, steps + 1):
                    u = k / steps
                    v = 1 - u
                    px = v**3*p0[0] + 3*v*v*u*x1 + 3*v*u*u*x2 + u**3*x
                    py = v**3*p0[1] + 3*v*v*u*y1 + 3*v*u*u*y2 + u**3*y
                    pts.append((px, py))
                cur = (x, y); last_ctrl = (x2, y2)
            elif c in ("Q", "T"):
                if c == "Q":
                    x1, y1, x, y = [num() for _ in range(4)]
                    if rel:
                        x1, y1, x, y = cur[0]+x1, cur[1]+y1, cur[0]+x, cur[1]+y
                else:
                    x, y = num(), num()
                    if rel:
                        x, y = cur[0]+x, cur[1]+y
                    x1, y1 = (2*cur[0]-last_ctrl[0], 2*cur[1]-last_ctrl[1]) if last_ctrl else cur
                p0 = cur
                for k in range(1, steps + 1):
                    u = k / steps; v = 1 - u
                    px = v*v*p0[0] + 2*v*u*x1 + u*u*x
                    py = v*v*p0[1] + 2*v*u*y1 + u*u*y
                    pts.append((px, py))
                cur = (x, y); last_ctrl = (x1, y1)
            elif c == "A":
                rx, ry, rot, laf, sf, x, y = [num() for _ in range(7)]
                if rel: x, y = cur[0] + x, cur[1] + y
                cur = (x, y); pts.append(cur)
                last_ctrl = None
            else:
                cmd = None
        except IndexError:
            break
    return pts


def element_bbox(el: ET.Element, base=(1, 0, 0, 1, 0, 0)):
    """Approximate bbox (x0,y0,x1,y1) of a leaf element in root coordinates; None if unknown."""
    tag = local(el.tag)
    m = mat_mul(base, element_transform(el))
    xs, ys = [], []
    if tag == "rect":
        x = numeric(get_attr(el, "x"), 0) or 0
        y = numeric(get_attr(el, "y"), 0) or 0
        w = numeric(get_attr(el, "width"), 0) or 0
        h = numeric(get_attr(el, "height"), 0) or 0
        for px, py in ((x, y), (x+w, y), (x+w, y+h), (x, y+h)):
            qx, qy = apply_mat(m, px, py); xs.append(qx); ys.append(qy)
    elif tag in ("circle", "ellipse"):
        cx = numeric(get_attr(el, "cx"), 0) or 0
        cy = numeric(get_attr(el, "cy"), 0) or 0
        rx = numeric(get_attr(el, "r")) or numeric(get_attr(el, "rx"), 0) or 0
        ry = numeric(get_attr(el, "r")) or numeric(get_attr(el, "ry"), 0) or 0
        for px, py in ((cx-rx, cy-ry), (cx+rx, cy+ry)):
            qx, qy = apply_mat(m, px, py); xs.append(qx); ys.append(qy)
    elif tag == "line":
        for k in ("x1", "y1", "x2", "y2"):
            pass
        x1 = numeric(get_attr(el, "x1"), 0) or 0; y1 = numeric(get_attr(el, "y1"), 0) or 0
        x2 = numeric(get_attr(el, "x2"), 0) or 0; y2 = numeric(get_attr(el, "y2"), 0) or 0
        for px, py in ((x1, y1), (x2, y2)):
            qx, qy = apply_mat(m, px, py); xs.append(qx); ys.append(qy)
    elif tag in ("polyline", "polygon"):
        nums = [float(t) for t in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", get_attr(el, "points") or "")]
        for i in range(0, len(nums) - 1, 2):
            qx, qy = apply_mat(m, nums[i], nums[i+1]); xs.append(qx); ys.append(qy)
    elif tag == "path":
        for px, py in flatten_path(get_attr(el, "d") or "", steps=4):
            qx, qy = apply_mat(m, px, py); xs.append(qx); ys.append(qy)
    elif tag == "text":
        x = numeric(get_attr(el, "x"), 0) or 0
        y = numeric(get_attr(el, "y"), 0) or 0
        fs = numeric(get_attr(el, "font-size"), 14) or 14
        txt = "".join(el.itertext())
        w = max(fs, fs * 0.6 * len(txt))
        for px, py in ((x, y - fs), (x + w, y + fs * 0.3)):
            qx, qy = apply_mat(m, px, py); xs.append(qx); ys.append(qy)
    else:
        return None
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def group_bbox(el: ET.Element, base=(1, 0, 0, 1, 0, 0)):
    m = mat_mul(base, element_transform(el))
    xs, ys = [], []
    for ch in el:
        b = element_bbox(ch, m)
        if b:
            xs += [b[0], b[2]]; ys += [b[1], b[3]]
        gcd = group_bbox(ch, m) if local(ch.tag) in ("g", "svg", "a", "switch") else None
        if gcd:
            xs += [gcd[0], gcd[2]]; ys += [gcd[1], gcd[3]]
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def clone(el: ET.Element) -> ET.Element:
    return copy.deepcopy(el)


def element_text(el: ET.Element) -> str:
    return "".join(el.itertext()).strip()


def set_element_text(el: ET.Element, new_text: str) -> None:
    """Replace text content, dropping child tspans (keeps the element attrs)."""
    for ch in list(el):
        el.remove(ch)
    el.text = new_text


def escape_xml_text(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
