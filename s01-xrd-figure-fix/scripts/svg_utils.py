#!/usr/bin/env python3
"""SVG 解析/测量/最小编辑工具（标准库 xml.etree）。

只做"读懂图稿"所需的事：绝对坐标（transform 合成）、文本、颜色、形状 bbox、
路径点、面板切分、坐标轴刻度拟合。编辑只改文本内容与颜色属性，不动曲线几何。
"""
from __future__ import annotations

import colorsys
import math
import re
import unicodedata
import xml.etree.ElementTree as ET

NAMED_COLORS = {
    "black": "#000000", "white": "#ffffff", "red": "#ff0000", "green": "#008000", "blue": "#0000ff",
    "yellow": "#ffff00", "cyan": "#00ffff", "magenta": "#ff00ff", "gray": "#808080", "grey": "#808080",
    "orange": "#ffa500", "purple": "#800080", "brown": "#a52a2a", "pink": "#ffc0cb",
    "navy": "#000080", "teal": "#008080", "olive": "#808000", "maroon": "#800000", "lime": "#00ff00",
    "darkblue": "#00008b", "darkred": "#8b0000", "darkgreen": "#006400", "lightgray": "#d3d3d3",
    "lightgrey": "#d3d3d3", "dimgray": "#696969", "darkgray": "#a9a9a9",
}


def local(tag):
    return tag.split("}")[-1] if isinstance(tag, str) else ""


def parse_style(s):
    out = {}
    if not s:
        return out
    for part in str(s).split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def norm_color(v):
    if not isinstance(v, str):
        return None
    s = v.strip()
    low = s.lower()
    if not s or low in ("none", "transparent", "inherit", "currentcolor"):
        return None
    if low in NAMED_COLORS:
        return NAMED_COLORS[low]
    if re.match(r"^#[0-9a-fA-F]{3}$", s):
        return ("#" + "".join(ch * 2 for ch in s[1:])).lower()
    if re.match(r"^#[0-9a-fA-F]{6}$", s):
        return s.lower()
    if re.match(r"^#[0-9a-fA-F]{8}$", s):
        return s[:7].lower()
    m = re.match(r"^rgba?\(([^)]+)\)$", low)
    if m:
        parts = [p.strip() for p in m.group(1).replace("/", ",").split(",")]
        if len(parts) >= 3:
            try:
                rgb = []
                for p in parts[:3]:
                    if p.endswith("%"):
                        rgb.append(int(round(float(p[:-1]) * 2.55)))
                    else:
                        rgb.append(int(round(float(p))))
                return "#%02x%02x%02x" % tuple(max(0, min(255, c)) for c in rgb)
            except Exception:
                return None
    m = re.match(r"^rgb\s+([\d.]+)%\s+([\d.]+)%\s+([\d.]+)%$", low)
    if m:
        try:
            rgb = [int(round(float(x) * 2.55)) for x in m.groups()]
            return "#%02x%02x%02x" % tuple(max(0, min(255, c)) for c in rgb)
        except Exception:
            return None
    return s if s.startswith("url(") else None


def hex_to_rgb(c):
    c = norm_color(c)
    if not c or not c.startswith("#"):
        return None
    try:
        return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
    except Exception:
        return None


def color_distance(a, b):
    ra, rb = hex_to_rgb(a), hex_to_rgb(b)
    if ra is None or rb is None:
        return 1e9
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(ra, rb)))


def color_hue(c):
    rgb = hex_to_rgb(c)
    if rgb is None:
        return None
    return colorsys.rgb_to_hsv(*(v / 255.0 for v in rgb))[0]


# --------------------------------------------------------------------------
# 变换
# --------------------------------------------------------------------------
IDENT = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def mat_mul(m1, m2):
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + c1 * b2, b1 * a2 + d1 * b2,
            a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1, b1 * e2 + d1 * f2 + f1)


def parse_transform(s):
    m = IDENT
    if not s:
        return m
    for name, args in re.findall(r"([a-zA-Z]+)\s*\(([^)]*)\)", s):
        nums = []
        for tok in re.split(r"[,\s]+", args.strip()):
            if not tok:
                continue
            try:
                nums.append(float(tok))
            except ValueError:
                nums = []
                break
        if not nums:
            continue
        name = name.lower()
        t = None
        if name == "translate":
            tx = nums[0]
            ty = nums[1] if len(nums) > 1 else 0.0
            t = (1.0, 0.0, 0.0, 1.0, tx, ty)
        elif name == "scale":
            sx = nums[0]
            sy = nums[1] if len(nums) > 1 else sx
            t = (sx, 0.0, 0.0, sy, 0.0, 0.0)
        elif name == "rotate":
            ang = math.radians(nums[0])
            ca, sa = math.cos(ang), math.sin(ang)
            if len(nums) >= 3:
                cx, cy = nums[1], nums[2]
                t = mat_mul(mat_mul((1, 0, 0, 1, cx, cy), (ca, sa, -sa, ca, 0, 0)), (1, 0, 0, 1, -cx, -cy))
            else:
                t = (ca, sa, -sa, ca, 0.0, 0.0)
        elif name == "matrix" and len(nums) >= 6:
            t = tuple(nums[:6])
        elif name == "skewx":
            t = (1.0, 0.0, math.tan(math.radians(nums[0])), 1.0, 0.0, 0.0)
        elif name == "skewy":
            t = (1.0, math.tan(math.radians(nums[0])), 0.0, 1.0, 0.0, 0.0)
        if t:
            m = mat_mul(m, t)
    return m


def apply_mat(m, x, y):
    a, b, c, d, e, f = m
    return a * x + c * y + e, b * x + d * y + f


def mat_scale(m):
    a, b, c, d, _, _ = m
    return math.sqrt(abs(a * d - b * c)) or 1.0


# --------------------------------------------------------------------------
# 路径点
# --------------------------------------------------------------------------
def path_points(d):
    if not d:
        return []
    toks = re.findall(r"[MmZzLlHhVvCcSsQqTtAa]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", d)
    pts = []
    i = 0
    cmd = None
    cx = cy = 0.0
    sx = sy = 0.0
    while i < len(toks):
        tok = toks[i]
        if re.match(r"^[A-Za-z]$", tok):
            cmd = tok
            i += 1
            if cmd in "Zz":
                cx, cy = sx, sy
            continue
        if cmd is None:
            break
        rel = cmd.islower()
        c = cmd.upper()
        try:
            if c == "M":
                x, y = float(toks[i]), float(toks[i + 1]); i += 2
                if rel:
                    x += cx; y += cy
                cx, cy = x, y
                sx, sy = x, y
                pts.append((cx, cy))
                cmd = "l" if rel else "L"
            elif c == "L":
                x, y = float(toks[i]), float(toks[i + 1]); i += 2
                if rel:
                    x += cx; y += cy
                cx, cy = x, y
                pts.append((cx, cy))
            elif c == "H":
                x = float(toks[i]); i += 1
                if rel:
                    x += cx
                cx = x
                pts.append((cx, cy))
            elif c == "V":
                y = float(toks[i]); i += 1
                if rel:
                    y += cy
                cy = y
                pts.append((cx, cy))
            elif c == "C":
                nums = [float(toks[i + k]) for k in range(6)]; i += 6
                if rel:
                    nums = [nums[0] + cx, nums[1] + cy, nums[2] + cx, nums[3] + cy, nums[4] + cx, nums[5] + cy]
                pts.extend([(nums[0], nums[1]), (nums[2], nums[3]), (nums[4], nums[5])])
                cx, cy = nums[4], nums[5]
            elif c == "S":
                nums = [float(toks[i + k]) for k in range(4)]; i += 4
                if rel:
                    nums = [nums[0] + cx, nums[1] + cy, nums[2] + cx, nums[3] + cy]
                pts.extend([(nums[0], nums[1]), (nums[2], nums[3])])
                cx, cy = nums[2], nums[3]
            elif c == "Q":
                nums = [float(toks[i + k]) for k in range(4)]; i += 4
                if rel:
                    nums = [nums[0] + cx, nums[1] + cy, nums[2] + cx, nums[3] + cy]
                pts.extend([(nums[0], nums[1]), (nums[2], nums[3])])
                cx, cy = nums[2], nums[3]
            elif c == "T":
                x, y = float(toks[i]), float(toks[i + 1]); i += 2
                if rel:
                    x += cx; y += cy
                cx, cy = x, y
                pts.append((cx, cy))
            elif c == "A":
                nums = [float(toks[i + k]) for k in range(7)]; i += 7
                x, y = nums[5], nums[6]
                if rel:
                    x += cx; y += cy
                cx, cy = x, y
                pts.append((cx, cy))
            else:
                i += 1
        except (IndexError, ValueError):
            break
    return pts


def parse_points_attr(s):
    pts = []
    if not s:
        return pts
    nums = [t for t in re.split(r"[,\s]+", s.strip()) if t]
    try:
        vals = [float(t) for t in nums]
    except ValueError:
        return pts
    for i in range(0, len(vals) - 1, 2):
        pts.append((vals[i], vals[i + 1]))
    return pts


# --------------------------------------------------------------------------
# 文档模型
# --------------------------------------------------------------------------
def norm_name_text(s):
    """样品名归一化：NFKC、小写、去掉所有非字母数字。"""
    s = unicodedata.normalize("NFKC", str(s)).lower()
    s = s.translate(str.maketrans("₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹", "01234567890123456789"))
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", s)


class SvgDoc:
    def __init__(self, path):
        self.path = str(path)
        self.tree = ET.parse(str(path))
        self.root = self.tree.getroot()
        self.parent = {}
        self.index = {}
        self._abs_cache = {}
        self._build(self.root, None)
        self.css_rules = self._parse_css()
        self.width = self._num(self.root.get("width"), 0) or self._num(self.root.get("viewBox", "0 0 0 0").split()[2] if self.root.get("viewBox") else 0, 0)
        self.height = self._num(self.root.get("height"), 0) or self._num(self.root.get("viewBox", "0 0 0 0").split()[3] if self.root.get("viewBox") else 0, 0)
        if not self.width or not self.height:
            # 尝试从 viewBox / 最大 bbox
            vb = self.root.get("viewBox")
            if vb:
                parts = [float(x) for x in re.split(r"[,\s]+", vb.strip()) if x]
                if len(parts) == 4:
                    self.width, self.height = parts[2], parts[3]
        self.all_nodes = list(self.index.keys())

    def _parse_css(self):
        rules = []
        for el in self.root.iter():
            if local(el.tag) != "style" or not el.text:
                continue
            txt = re.sub(r"/\*.*?\*/", "", el.text, flags=re.S)
            for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", txt):
                decl = parse_style(m.group(2))
                for sel in m.group(1).split(","):
                    sel = sel.strip()
                    if not sel or sel.startswith("@"):
                        continue
                    token = sel.split()[-1]
                    if token.startswith("."):
                        rules.append(("class", token[1:], decl))
                    elif token.startswith("#"):
                        rules.append(("id", token[1:], decl))
                    elif re.match(r"^[a-zA-Z][a-zA-Z0-9_-]*$", token):
                        rules.append(("tag", token.lower(), decl))
        return rules

    def _css_decls(self, node):
        out = {}
        if not getattr(self, "css_rules", None):
            return out
        classes = set((node.get("class") or "").split())
        nid = node.get("id")
        t = local(node.tag).lower()
        for typ, key, decl in self.css_rules:
            if (typ == "class" and key in classes) or (typ == "id" and nid == key) or (typ == "tag" and key == t):
                out.update(decl)
        return out

    @staticmethod
    def _num(v, default=0.0):
        try:
            return float(v)
        except Exception:
            return default

    def _build(self, el, parent):
        self.parent[el] = parent
        self.index[el] = len(self.index)
        for ch in list(el):
            self._build(ch, el)

    def tag(self, el):
        return local(el.tag)

    def attr(self, el, name, inherited=False):
        """取属性：style 优先于 attribute；inherited 时沿祖先查找。"""
        node = el
        while node is not None:
            style = parse_style(node.get("style"))
            if name in style:
                return style[name], node
            if node.get(name) is not None:
                return node.get(name), node
            css = self._css_decls(node)
            if name in css:
                return css[name], node
            if not inherited:
                break
            node = self.parent.get(node)
        return None, None

    def abs_matrix(self, el):
        if el in self._abs_cache:
            return self._abs_cache[el]
        local_m = parse_transform(el.get("transform"))
        p = self.parent.get(el)
        m = mat_mul(self.abs_matrix(p), local_m) if p is not None else local_m
        self._abs_cache[el] = m
        return m

    def eff_color(self, el, role="fill", default=None):
        v, _ = self.attr(el, role, inherited=True)
        c = norm_color(v)
        if c is None and role == "fill" and default is not None:
            # 继承链上没有 fill 时，SVG 默认 fill 为 black（文本/形状）
            v2, node2 = self.attr(el, "fill", inherited=True)
            if v2 is None:
                return default
        return c

    def point(self, el, x, y):
        return apply_mat(self.abs_matrix(el), x, y)

    # ---- 遍历 ----
    def iter_elements(self):
        for el in self.index:
            yield el

    def text_nodes(self):
        out = []
        for el in self.index:
            if self.tag(el) == "text":
                out.append(el)
        return out

    def shape_nodes(self):
        out = []
        for el in self.index:
            if self.tag(el) in ("rect", "line", "circle", "ellipse", "polygon", "polyline", "path", "use", "image"):
                out.append(el)
        return out

    def ancestors(self, el):
        out = []
        p = self.parent.get(el)
        while p is not None:
            out.append(p)
            p = self.parent.get(p)
        return out

    def desc_attrs(self, el):
        """祖先链上的 id/class 拼接（用于关联样本/面板）。"""
        parts = []
        for node in [el] + self.ancestors(el):
            for a in ("id", "class", "data-sample", "data-panel", "data-series", "data-name", "aria-label"):
                v = node.get(a)
                if v:
                    parts.append(str(v))
        return " ".join(parts)

    # ---- 文本测量 ----
    def text_info(self, el):
        raw = "".join(el.itertext())
        txt = raw.strip()
        if not txt:
            return None
        x = self._num(el.get("x"), 0.0)
        y = self._num(el.get("y"), 0.0)
        if el.get("x") is None or el.get("y") is None:
            # 可能由 dx/dy 或父 transform 提供；用 0 兜底
            pass
        ax, ay = self.point(el, x, y)
        m = self.abs_matrix(el)
        scale = mat_scale(m)
        fsize_raw, _ = self.attr(el, "font-size", inherited=True)
        fsize_local = self._num(fsize_raw, 14.0)
        fsize = fsize_local * scale
        anchor, _ = self.attr(el, "text-anchor", inherited=True)
        anchor = (anchor or "start").strip().lower()
        fill, _ = self.attr(el, "fill", inherited=True)
        color = norm_color(fill) or "#000000"
        # 宽度估算（先按局部字号，再乘 transform 缩放）
        width = 0.0
        for ch in txt:
            eaw = unicodedata.east_asian_width(ch)
            width += fsize_local * (1.0 if eaw in ("W", "F") else 0.56)
        width *= scale if scale > 0 else 1.0
        if anchor == "middle":
            left, center = ax - width / 2, ax
        elif anchor == "end":
            left, center = ax - width, ax - width / 2
        else:
            left, center = ax, ax + width / 2
        return {"node": el, "raw": raw, "text": txt, "x": ax, "y": ay, "left": left,
                "center_x": center, "width": width, "height": fsize, "anchor": anchor,
                "font_size": fsize, "color": color, "scale": scale}

    def shape_info(self, el):
        t = self.tag(el)
        m = self.abs_matrix(el)
        pts = []
        if t == "rect":
            x, y = self._num(el.get("x")), self._num(el.get("y"))
            w, h = self._num(el.get("width")), self._num(el.get("height"))
            pts = [self.point(el, x, y), self.point(el, x + w, y), self.point(el, x + w, y + h), self.point(el, x, y + h)]
        elif t == "line":
            pts = [self.point(el, self._num(el.get("x1")), self._num(el.get("y1"))),
                   self.point(el, self._num(el.get("x2")), self._num(el.get("y2")))]
        elif t in ("circle", "ellipse"):
            cx, cy = self._num(el.get("cx")), self._num(el.get("cy"))
            rx = self._num(el.get("r")) or self._num(el.get("rx"))
            ry = self._num(el.get("r")) or self._num(el.get("ry"))
            pts = [self.point(el, cx - rx, cy - ry), self.point(el, cx + rx, cy + ry)]
        elif t in ("polygon", "polyline"):
            for (x, y) in parse_points_attr(el.get("points")):
                pts.append(self.point(el, x, y))
        elif t == "path":
            for (x, y) in path_points(el.get("d")):
                pts.append(self.point(el, x, y))
        elif t == "use":
            x, y = self._num(el.get("x")), self._num(el.get("y"))
            pts = [self.point(el, x, y)]
        if not pts:
            return None
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        fill_v, _ = self.attr(el, "fill", inherited=True)
        stroke_v, _ = self.attr(el, "stroke", inherited=True)
        fill = norm_color(fill_v)
        stroke = norm_color(stroke_v)
        return {"node": el, "tag": t, "bbox": [min(xs), min(ys), max(xs), max(ys)], "points": pts,
                "n_points": len(pts), "fill": fill, "stroke": stroke,
                "color": stroke or fill, "attrs": dict(el.attrib)}

    def serialize(self, out_path):
        # 注册常见命名空间，避免 ns0 前缀
        try:
            ns = self.root.tag.split("}")[0].lstrip("{") if "}" in self.root.tag else ""
            if ns:
                ET.register_namespace("", ns)
            ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
            ET.register_namespace("dc", "http://purl.org/dc/elements/1.1/")
            ET.register_namespace("cc", "http://creativecommons.org/ns#")
            ET.register_namespace("rdf", "http://www.w3.org/1999/02/22-rdf-syntax-ns#")
            ET.register_namespace("inkscape", "http://www.inkscape.org/namespaces/inkscape")
            ET.register_namespace("sodipodi", "http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd")
        except Exception:
            pass
        body = ET.tostring(self.root, encoding="unicode")
        if not body.lstrip().startswith("<?xml"):
            body = '<?xml version="1.0" encoding="UTF-8"?>\n' + body
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(body)
            if not body.endswith("\n"):
                fh.write("\n")

    # ---- 编辑辅助 ----
    def set_text(self, el, new_text):
        old = "".join(el.itertext())
        if len(el) == 0:
            el.text = new_text
        elif len(el) == 1 and self.tag(el[0]) == "tspan" and len(el[0]) == 0:
            # 保留 tspan 样式
            if el.text and el.text.strip():
                el.text = new_text
            else:
                el[0].text = new_text
        else:
            el.text = new_text
            for ch in list(el):
                el.remove(ch)
        return old

    def set_paint(self, el, role, new_color):
        """设置 fill 或 stroke（同时处理 style 内联与属性）。"""
        new_color = norm_color(new_color) or new_color
        style = parse_style(el.get("style"))
        changed = False
        if role in style:
            style[role] = new_color
            changed = True
        if el.get(role) is not None or not changed:
            el.set(role, new_color)
            changed = True
        if style:
            el.set("style", ";".join(f"{k}:{v}" for k, v in style.items()))
        # 若祖先设置了 fill/stroke 而当前节点没有显式设置，此处已显式覆盖
        return changed
