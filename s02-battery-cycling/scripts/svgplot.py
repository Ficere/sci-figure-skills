#!/usr/bin/env python3
"""极简、纯标准库的 SVG 科学绘图库（用于电池充放电与循环性能图）。

只输出基础 SVG 元素（rect/line/path/circle/text/g），不依赖 matplotlib/Pillow；
所有数值以属性/文本写入，便于渲染与审计。
"""
from __future__ import annotations

import math
from xml.sax.saxutils import escape

FONT = "Arial, Helvetica, 'DejaVu Sans', sans-serif"
INK = "#1a1a1a"
MUTED = "#555555"
GRID = "#e3e6ea"


def fmt_num(v, decimals=None):
    if v is None:
        return ""
    if decimals is None:
        a = abs(v)
        if a >= 1000:
            decimals = 0
        elif a >= 100:
            decimals = 1
        elif a >= 10:
            decimals = 2
        elif a >= 1:
            decimals = 2
        else:
            decimals = 3
    s = f"{v:.{decimals}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def nice_ticks(vmin, vmax, target=6):
    """返回 (ticks, step, decimals)。"""
    if vmin is None or vmax is None:
        return [0, 1], 1, 0
    if vmax < vmin:
        vmin, vmax = vmax, vmin
    span = vmax - vmin
    if span <= 1e-12:
        span = abs(vmax) if vmax else 1.0
        vmin = vmin - span * 0.5
        vmax = vmax + span * 0.5
    raw = span / max(1, target - 1)
    exp = math.floor(math.log10(raw))
    frac = raw / (10 ** exp)
    if frac <= 1:
        nice = 1
    elif frac <= 2:
        nice = 2
    elif frac <= 2.5:
        nice = 2.5
    elif frac <= 5:
        nice = 5
    else:
        nice = 10
    step = nice * (10 ** exp)
    start = math.floor(vmin / step + 1e-9) * step
    end = math.ceil(vmax / step - 1e-9) * step
    ticks = []
    n = int(round((end - start) / step)) + 1
    if n > 40:
        return nice_ticks(vmin, vmax, target + 2)
    for i in range(n):
        ticks.append(round(start + i * step, 10))
    # 小数位：让相邻刻度可区分
    decimals = 0
    if step < 1:
        decimals = min(6, max(0, -math.floor(math.log10(step)) + (1 if abs(step * 10 ** (-math.floor(math.log10(step))) - round(step * 10 ** (-math.floor(math.log10(step))))) > 1e-9 else 0)))
    elif abs(step - round(step)) > 1e-9:
        decimals = 1
    return ticks, step, decimals


class SVG:
    def __init__(self, width, height, background="#ffffff", title="", desc=""):
        self.width = float(width)
        self.height = float(height)
        self.background = background
        self.parts = []
        self.title = title
        self.desc = desc
        self.defs = []

    def add(self, s):
        self.parts.append(s)

    def rect(self, x, y, w, h, fill="none", stroke="none", sw=1, rx=0, opacity=None, extra=""):
        op = f' opacity="{opacity}"' if opacity is not None else ""
        rxattr = f' rx="{rx}"' if rx else ""
        self.add(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}"{rxattr} '
                 f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{op}{extra}/>')

    def line(self, x1, y1, x2, y2, stroke=INK, sw=1, dash=None, opacity=None, extra=""):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        op = f' opacity="{opacity}"' if opacity is not None else ""
        self.add(f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
                 f'stroke="{stroke}" stroke-width="{sw}"{d}{op}{extra}/>')

    def text(self, x, y, s, size=14, fill=INK, anchor="start", weight="normal",
             rotate=None, family=None, extra="", opacity=None):
        fam = family or FONT
        tr = f' transform="rotate({rotate} {x:.2f} {y:.2f})"' if rotate is not None else ""
        op = f' opacity="{opacity}"' if opacity is not None else ""
        self.add(f'<text x="{x:.2f}" y="{y:.2f}" font-family="{fam}" font-size="{size}" '
                 f'fill="{fill}" text-anchor="{anchor}" font-weight="{weight}"{tr}{op}{extra}>'
                 f'{escape(str(s))}</text>')

    def path(self, d, stroke=INK, sw=2, fill="none", dash=None, opacity=None, extra=""):
        ds = f' stroke-dasharray="{dash}"' if dash else ""
        op = f' opacity="{opacity}"' if opacity is not None else ""
        self.add(f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" '
                 f'stroke-linejoin="round" stroke-linecap="round"{ds}{op}{extra}/>')

    def circle(self, cx, cy, r, fill=INK, stroke="none", sw=1, opacity=None, extra=""):
        op = f' opacity="{opacity}"' if opacity is not None else ""
        self.add(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r}" fill="{fill}" stroke="{stroke}" '
                 f'stroke-width="{sw}"{op}{extra}/>')

    def polygon(self, points, fill=INK, stroke="none", sw=1, opacity=None, extra=""):
        pts = " ".join(f"{x:.2f},{y:.2f}" for x, y in points)
        op = f' opacity="{opacity}"' if opacity is not None else ""
        self.add(f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{op}{extra}/>')

    def to_string(self):
        head = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width:.0f}" height="{self.height:.0f}" '
            f'viewBox="0 0 {self.width:.0f} {self.height:.0f}" role="img">\n'
        )
        meta = ""
        if self.title:
            meta += f"  <title>{escape(self.title)}</title>\n"
        if self.desc:
            meta += f"  <desc>{escape(self.desc)}</desc>\n"
        bg = f'  <rect x="0" y="0" width="{self.width:.0f}" height="{self.height:.0f}" fill="{self.background}"/>\n'
        defs = "".join(f"  {d}\n" for d in self.defs)
        body = "".join(f"  {p}\n" for p in self.parts)
        return head + meta + defs + bg + body + "</svg>\n"


class Plot:
    """一个坐标面板（可带右侧副轴）。坐标：x0,y0 左上角，w,h 像素。"""

    def __init__(self, svg: SVG, x0, y0, w, h, xlim, ylim, xlabel="", ylabel="",
                 title="", x_decimals=None, y_decimals=None, x_fmt=None, y_fmt=None,
                 xticks=None, yticks=None, y2lim=None, y2label="", y2ticks=None,
                 y2_decimals=None, grid=True, xlabel2=""):
        self.svg = svg
        self.x0, self.y0, self.w, self.h = x0, y0, w, h
        self.xlim = list(xlim)
        self.ylim = list(ylim)
        self.y2lim = list(y2lim) if y2lim else None
        self.xlabel = xlabel
        self.ylabel = ylabel
        self.y2label = y2label
        self.title = title
        self.grid = grid
        self.x_fmt = x_fmt or (lambda v: fmt_num(v, x_decimals))
        self.y_fmt = y_fmt or (lambda v: fmt_num(v, y_decimals))
        self.y2_fmt = (lambda v: fmt_num(v, y2_decimals)) if y2lim else None
        self.xticks = xticks
        self.yticks = yticks
        self.y2ticks = y2ticks
        self.xlabel2 = xlabel2

    # 坐标变换
    def sx(self, v):
        lo, hi = self.xlim
        if hi == lo:
            hi = lo + 1
        return self.x0 + (v - lo) / (hi - lo) * self.w

    def sy(self, v):
        lo, hi = self.ylim
        if hi == lo:
            hi = lo + 1
        return self.y0 + self.h - (v - lo) / (hi - lo) * self.h

    def sy2(self, v):
        lo, hi = self.y2lim
        if hi == lo:
            hi = lo + 1
        return self.y0 + self.h - (v - lo) / (hi - lo) * self.h

    def draw_axes(self):
        svg = self.svg
        svg.rect(self.x0, self.y0, self.w, self.h, fill="#ffffff", stroke="none")
        if self.grid:
            if self.xticks is None:
                self.xticks, _, _ = nice_ticks(self.xlim[0], self.xlim[1])
            if self.yticks is None:
                self.yticks, _, _ = nice_ticks(self.ylim[0], self.ylim[1])
            for t in self.xticks:
                if self.xlim[0] - 1e-9 <= t <= self.xlim[1] + 1e-9:
                    x = self.sx(t)
                    svg.line(x, self.y0, x, self.y0 + self.h, stroke=GRID, sw=1)
            for t in self.yticks:
                if self.ylim[0] - 1e-9 <= t <= self.ylim[1] + 1e-9:
                    y = self.sy(t)
                    svg.line(self.x0, y, self.x0 + self.w, y, stroke=GRID, sw=1)
        # frame
        svg.rect(self.x0, self.y0, self.w, self.h, fill="none", stroke=INK, sw=1.4)
        # x ticks
        if self.xticks is None:
            self.xticks, _, _ = nice_ticks(self.xlim[0], self.xlim[1])
        for t in self.xticks:
            if self.xlim[0] - 1e-9 <= t <= self.xlim[1] + 1e-9:
                x = self.sx(t)
                svg.line(x, self.y0 + self.h, x, self.y0 + self.h + 6, stroke=INK, sw=1.2)
                svg.text(x, self.y0 + self.h + 22, self.x_fmt(t), size=13, anchor="middle", fill=INK)
        if self.yticks is None:
            self.yticks, _, _ = nice_ticks(self.ylim[0], self.ylim[1])
        for t in self.yticks:
            if self.ylim[0] - 1e-9 <= t <= self.ylim[1] + 1e-9:
                y = self.sy(t)
                svg.line(self.x0 - 6, y, self.x0, y, stroke=INK, sw=1.2)
                svg.text(self.x0 - 10, y + 4.5, self.y_fmt(t), size=13, anchor="end", fill=INK)
        # 右轴
        if self.y2lim is not None:
            if self.y2ticks is None:
                self.y2ticks, _, _ = nice_ticks(self.y2lim[0], self.y2lim[1])
            for t in self.y2ticks:
                if self.y2lim[0] - 1e-9 <= t <= self.y2lim[1] + 1e-9:
                    y = self.sy2(t)
                    svg.line(self.x0 + self.w, y, self.x0 + self.w + 6, y, stroke=INK, sw=1.2)
                    svg.text(self.x0 + self.w + 10, y + 4.5, self.y2_fmt(t), size=13, anchor="start", fill=INK)
            if self.y2label:
                svg.text(self.x0 + self.w + 72, self.y0 + self.h / 2, self.y2label, size=15,
                         anchor="middle", fill=INK, rotate=-90)
        # labels
        if self.xlabel:
            svg.text(self.x0 + self.w / 2, self.y0 + self.h + 50, self.xlabel, size=15, anchor="middle", fill=INK)
        if self.xlabel2:
            svg.text(self.x0 + self.w / 2, self.y0 + self.h + 70, self.xlabel2, size=12, anchor="middle", fill=MUTED)
        if self.ylabel:
            svg.text(self.x0 - 68, self.y0 + self.h / 2, self.ylabel, size=15, anchor="middle",
                     fill=INK, rotate=-90)
        if self.title:
            svg.text(self.x0 + self.w / 2, self.y0 - 22, self.title, size=17, anchor="middle",
                     fill=INK, weight="bold")

    def _segments(self, xs, ys):
        segs = []
        cur = []
        for x, y in zip(xs, ys):
            if x is None or y is None or (isinstance(x, float) and math.isnan(x)) or (isinstance(y, float) and math.isnan(y)):
                if cur:
                    segs.append(cur)
                    cur = []
            else:
                cur.append((self.sx(x), self.sy(y)))
        if cur:
            segs.append(cur)
        return segs

    def line_series(self, xs, ys, color="#1f77b4", sw=2.2, dash=None, markers=None, marker_size=4.5,
                    label="", attrs="", zorder=2, opacity=None, connect=True):
        svg = self.svg
        segs = self._segments(xs, ys) if connect else [[(self.sx(x), self.sy(y))] for x, y in zip(xs, ys)
                                                       if x is not None and y is not None]
        if not segs:
            return
        d = " ".join("M " + " L ".join(f"{px:.2f} {py:.2f}" for px, py in seg) for seg in segs if seg)
        svg.path(d, stroke=color, sw=sw, dash=dash, opacity=opacity, extra=f' data-label="{escape(label)}"{attrs}')
        if markers:
            for x, y in zip(xs, ys):
                if x is None or y is None:
                    continue
                cx, cy = self.sx(x), self.sy(y)
                if markers == "circle":
                    svg.circle(cx, cy, marker_size, fill=color, stroke="#ffffff", sw=1.0,
                               extra=f' data-cycle="{x}" data-value="{y}"')
                elif markers == "square":
                    svg.rect(cx - marker_size, cy - marker_size, 2 * marker_size, 2 * marker_size,
                             fill=color, stroke="#ffffff", sw=1.0,
                             extra=f' data-cycle="{x}" data-value="{y}"')
                elif markers == "triangle":
                    svg.polygon([(cx, cy - marker_size * 1.15), (cx - marker_size * 1.1, cy + marker_size * 0.85),
                                 (cx + marker_size * 1.0, cy + marker_size * 0.8)], fill=color, stroke="#ffffff", sw=1.0,
                                extra=f' data-cycle="{x}" data-value="{y}"')
                elif markers == "diamond":
                    svg.polygon([(cx, cy - marker_size * 1.2), (cx + marker_size, cy), (cx, cy + marker_size * 1.2),
                                 (cx - marker_size, cy)], fill=color, stroke="#ffffff", sw=1.0,
                                extra=f' data-cycle="{x}" data-value="{y}"')

    def markers_only(self, xs, ys, color="#1f77b4", shape="circle", size=4.5, label=""):
        for x, y in zip(xs, ys):
            if x is None or y is None:
                continue
            cx, cy = self.sx(x), self.sy(y)
            attrs = f' data-cycle="{x}" data-value="{y}" data-label="{escape(label)}"'
            if shape == "circle":
                self.svg.circle(cx, cy, size, fill=color, stroke="#ffffff", sw=1.0, extra=attrs)
            elif shape == "square":
                self.svg.rect(cx - size, cy - size, 2 * size, 2 * size, fill=color, stroke="#ffffff", sw=1.0, extra=attrs)
            elif shape == "triangle":
                self.svg.polygon([(cx, cy - size * 1.2), (cx - size * 1.1, cy + size * 0.9),
                                  (cx + size * 1.1, cy + size * 0.9)], fill=color, stroke="#ffffff", sw=1.0, extra=attrs)
            elif shape == "diamond":
                self.svg.polygon([(cx, cy - size * 1.25), (cx + size, cy), (cx, cy + size * 1.25),
                                  (cx - size, cy)], fill=color, stroke="#ffffff", sw=1.0, extra=attrs)

    def line_series_y2(self, xs, ys, color="#2ca02c", sw=2.0, dash=None, markers=None,
                       marker_size=4.5, label="", attrs="", opacity=None):
        """画在右侧副轴上的折线/标记（缺失值断线）。"""
        svg = self.svg
        segs, cur = [], []
        for x, y in zip(xs, ys):
            if x is None or y is None:
                if cur:
                    segs.append(cur); cur = []
            else:
                cur.append((self.sx(x), self.sy2(y)))
        if cur:
            segs.append(cur)
        if not segs:
            return
        d = " ".join("M " + " L ".join(f"{px:.2f} {py:.2f}" for px, py in seg) for seg in segs if seg)
        svg.path(d, stroke=color, sw=sw, dash=dash, opacity=opacity, extra=f' data-label="{escape(label)}"{attrs}')
        if markers:
            for x, y in zip(xs, ys):
                if x is None or y is None:
                    continue
                cx, cy = self.sx(x), self.sy2(y)
                attrs_m = f' data-cycle="{x}" data-value="{y}" data-label="{escape(label)}"'
                if markers == "triangle":
                    svg.polygon([(cx, cy - marker_size * 1.2), (cx - marker_size * 1.1, cy + marker_size * 0.85),
                                 (cx + marker_size * 1.1, cy + marker_size * 0.85)],
                                fill=color, stroke="#ffffff", sw=1.0, extra=attrs_m)
                elif markers == "circle":
                    svg.circle(cx, cy, marker_size, fill=color, stroke="#ffffff", sw=1.0, extra=attrs_m)
                elif markers == "square":
                    svg.rect(cx - marker_size, cy - marker_size, 2 * marker_size, 2 * marker_size,
                             fill=color, stroke="#ffffff", sw=1.0, extra=attrs_m)
                elif markers == "diamond":
                    svg.polygon([(cx, cy - marker_size * 1.2), (cx + marker_size, cy),
                                 (cx, cy + marker_size * 1.2), (cx - marker_size, cy)],
                                fill=color, stroke="#ffffff", sw=1.0, extra=attrs_m)

    def legend(self, entries, loc="upper right", size=13, pad=10):
        """entries: [(label, kind, color, dash)]；kind: line/marker_circle/marker_square/marker_triangle/marker_diamond."""
        if not entries:
            return
        svg = self.svg
        lh = size * 1.55
        width = max(len(e[0]) for e in entries) * size * 0.56 + 56
        height = lh * len(entries) + pad * 2
        if loc == "upper right":
            bx, by = self.x0 + self.w - width - 12, self.y0 + 12
        elif loc == "upper left":
            bx, by = self.x0 + 12, self.y0 + 12
        elif loc == "lower left":
            bx, by = self.x0 + 12, self.y0 + self.h - height - 12
        elif loc == "lower right":
            bx, by = self.x0 + self.w - width - 12, self.y0 + self.h - height - 12
        elif loc == "below":
            bx, by = self.x0 + 12, self.y0 + self.h + 70
        else:
            bx, by = self.x0 + 12, self.y0 + 12
        svg.rect(bx, by, width, height, fill="#ffffff", stroke="#c9ced6", sw=1, rx=4, opacity=0.94)
        for i, (label, kind, color, dash) in enumerate(entries):
            cy = by + pad + lh * (i + 0.5)
            x1, x2 = bx + 10, bx + 34
            if kind == "line":
                svg.line(x1, cy, x2, cy, stroke=color, sw=2.4, dash=dash)
            elif kind == "marker_circle":
                svg.circle((x1 + x2) / 2, cy, 4.5, fill=color, stroke="#ffffff", sw=1)
            elif kind == "marker_square":
                svg.rect((x1 + x2) / 2 - 4.3, cy - 4.3, 8.6, 8.6, fill=color, stroke="#ffffff", sw=1)
            elif kind == "marker_triangle":
                cxm = (x1 + x2) / 2
                svg.polygon([(cxm, cy - 5.3), (cxm - 4.8, cy + 4.0), (cxm + 4.8, cy + 4.0)], fill=color, stroke="#ffffff", sw=1)
            elif kind == "marker_diamond":
                cxm = (x1 + x2) / 2
                svg.polygon([(cxm, cy - 5.6), (cxm + 4.6, cy), (cxm, cy + 5.6), (cxm - 4.6, cy)], fill=color, stroke="#ffffff", sw=1)
            svg.text(bx + 42, cy + size * 0.35, label, size=size, anchor="start", fill=INK)

    def legend_row(self, entries, center_x=None, y=None, size=12.5):
        """把图例排成一行（用于没有空余角落的面板下方）。entries: [(label, kind, color, dash)]。"""
        if not entries:
            return
        svg = self.svg
        if y is None:
            y = self.y0 + self.h + 86
        if center_x is None:
            center_x = self.x0 + self.w / 2
        item_widths = [42 + len(e[0]) * size * 0.56 + 26 for e in entries]
        total = sum(item_widths) - 26
        x = center_x - total / 2
        for (label, kind, color, dash), iw in zip(entries, item_widths):
            x1, x2 = x + 2, x + 28
            cy = y
            if kind == "line":
                svg.line(x1, cy, x2, cy, stroke=color, sw=2.4, dash=dash)
            elif kind == "marker_circle":
                svg.circle((x1 + x2) / 2, cy, 4.5, fill=color, stroke="#ffffff", sw=1)
            elif kind == "marker_square":
                svg.rect((x1 + x2) / 2 - 4.3, cy - 4.3, 8.6, 8.6, fill=color, stroke="#ffffff", sw=1)
            elif kind == "marker_triangle":
                cxm = (x1 + x2) / 2
                svg.polygon([(cxm, cy - 5.3), (cxm - 4.8, cy + 4.0), (cxm + 4.8, cy + 4.0)], fill=color, stroke="#ffffff", sw=1)
            svg.text(x + 36, cy + size * 0.35, label, size=size, anchor="start", fill=INK)
            x += iw

    def annotation_box(self, lines, x=None, y=None, size=12.5, align="left"):
        """在坐标区左上角画说明框；lines 是字符串或 (text, color) 列表。"""
        if not lines:
            return
        svg = self.svg
        lh = size * 1.55
        maxlen = max(len(l[0] if isinstance(l, tuple) else l) for l in lines)
        w = maxlen * size * 0.56 + 24
        h = lh * len(lines) + 16
        bx = self.x0 + 14 if x is None else x
        by = self.y0 + 14 if y is None else y
        svg.rect(bx, by, w, h, fill="#ffffff", stroke="#c9ced6", sw=1, rx=4, opacity=0.92)
        for i, line in enumerate(lines):
            txt, col = (line if isinstance(line, tuple) else (line, INK))
            svg.text(bx + 12, by + 18 + lh * i, txt, size=size, anchor="start", fill=col)
        return (bx, by, w, h)


def save_svg(svg: SVG, path):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(svg.to_string())
