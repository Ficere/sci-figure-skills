#!/usr/bin/env python3
"""svgplot.py - editable SVG renderer for digitized curve figures.

The output SVG is deliberately plain: every label is a ``<text>`` element and
every data object is a real ``<path>`` / ``<rect>`` / ``<circle>`` element.
No raster image is embedded, no text is converted to outlines, and each
series carries ``data-series`` / ``data-role`` attributes so the plot can be
restyled or edited in Inkscape / Illustrator / a text editor.

``render_svg(layout)`` takes the dictionary built by digitlib.py.
"""
from __future__ import annotations

import json
import math

FONT_FAMILY = ("'DejaVu Sans', 'Noto Sans CJK SC', 'PingFang SC', Arial, "
               "Helvetica, sans-serif")


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _px(cal, value):
    """Data value -> pixel coordinate along one axis using the calibration."""
    if value is None or cal is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    a = cal.get("a")
    b = cal.get("b")
    if a is None or b is None or a == 0:
        return None
    if cal.get("scale") == "log":
        if v <= 0:
            return None
        return (math.log10(v) - b) / a
    return (v - b) / a


def _fmt(x):
    if x is None:
        return "0"
    s = "%.2f" % float(x)
    if s.endswith(".00"):
        s = s[:-3]
    elif s.endswith("0") and "." in s:
        s = s[:-1]
    return s


def _text_width(s, fs):
    # rough estimate: CJK glyphs are ~1em, latin ~0.58em
    w = 0.0
    for ch in str(s):
        w += fs * (1.0 if ord(ch) > 0x2E7F else 0.58)
    return w


def _legend_location(loc):
    s = str(loc or "").lower()
    if any(w in s for w in ("outside", "below", "bottom outside", "right outside")):
        return "lower right"
    if any(w in s for w in ("upper left", "top left", "upperleft", "topleft", "左上")):
        return "upper left"
    if any(w in s for w in ("lower left", "bottom left", "lowerleft", "bottomleft", "左下")):
        return "lower left"
    if any(w in s for w in ("lower right", "bottom right", "lowerright", "bottomright", "右下")):
        return "lower right"
    if any(w in s for w in ("center", "middle", "中")):
        return "center right"
    return "upper right"


def render_svg(layout):
    """Return an SVG string for the digitized figure."""
    frame = layout["frame"]
    x0, y0, x1, y1 = (float(frame["x0"]), float(frame["y0"]),
                      float(frame["x1"]), float(frame["y1"]))
    W = int(layout.get("width") or 900)
    H = int(layout.get("height") or 600)
    calx = layout.get("calx") or {"a": 1.0, "b": 0.0, "scale": "linear"}
    caly = layout.get("caly") or {"a": -1.0, "b": 1.0, "scale": "linear"}
    xt = layout.get("x") or {}
    yt = layout.get("y") or {}
    title = layout.get("title")

    fs_tick = max(9, int(round(min(W, H) * 0.020)))
    fs_label = max(10, int(round(fs_tick * 1.06)))
    fs_title = max(11, int(round(fs_tick * 1.28)))
    fs_legend = fs_tick
    ticklen = max(4.0, round(fs_tick * 0.38))

    x_ticks = [t for t in (xt.get("ticks") or []) if t.get("pixel") is not None]
    y_ticks = [t for t in (yt.get("ticks") or []) if t.get("pixel") is not None]
    x_label = xt.get("label") or ""
    y_label = yt.get("label") or ""
    max_ylab = max([_text_width(t.get("label", ""), fs_tick) for t in y_ticks] or [0.0])
    max_xlab = max([_text_width(t.get("label", ""), fs_tick) for t in x_ticks] or [0.0])

    # canvas padding so that labels/titles outside the original frame are not clipped
    req_left = 8 + fs_label * 1.5 + max_ylab + ticklen + 8
    req_bottom = 8 + fs_tick * 1.45 + (fs_label * 1.55 if x_label else 0) + ticklen
    req_top = 8 + (fs_title * 1.8 if title else 0)
    pad_left = int(max(0, math.ceil(req_left - x0)))
    pad_top = int(max(0, math.ceil(req_top - y0)))
    pad_bottom = int(max(0, math.ceil(req_bottom - (H - y1))))
    pad_right = 8
    ox, oy = pad_left, pad_top
    W2 = W + pad_left + pad_right
    H2 = H + pad_top + pad_bottom

    out = []
    out.append('<?xml version="1.0" encoding="UTF-8"?>')
    out.append('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
               'viewBox="0 0 %d %d" font-family="%s" version="1.1">'
               % (W2, H2, W2, H2, FONT_FAMILY))
    out.append("<title>%s</title>" % esc(title or layout.get("name") or "Digitized figure"))
    note = layout.get("note") or ("Editable redraw reconstructed from a raster curve image; "
                                  "all labels are <text> and all data objects are SVG "
                                  "vectors. Values are estimates read from the image.")
    out.append("<desc>%s</desc>" % esc(note))
    meta_obj = layout.get("metadata") or {}
    try:
        meta_txt = json.dumps(meta_obj, ensure_ascii=False, sort_keys=True)
    except Exception:
        meta_txt = "{}"
    out.append("<metadata>%s</metadata>" % esc(meta_txt))
    out.append('<rect id="background" x="0" y="0" width="%d" height="%d" fill="#ffffff"/>'
               % (W2, H2))

    # ---- title -----------------------------------------------------------
    if title:
        out.append('<text id="figure-title" x="%s" y="%s" text-anchor="middle" '
                   'font-size="%d" font-weight="bold" fill="#111111">%s</text>'
                   % (_fmt((x0 + x1) / 2.0 + ox), _fmt(max(oy - 8, fs_title * 1.15)),
                      fs_title, esc(title)))

    # ---- axes -----------------------------------------------------------------
    out.append('<g id="axes" data-role="axes">')
    out.append('<rect id="plot-frame" x="%s" y="%s" width="%s" height="%s" '
               'fill="none" stroke="#222222" stroke-width="1.5" data-role="plot-frame"/>'
               % (_fmt(x0 + ox), _fmt(y0 + oy), _fmt(x1 - x0), _fmt(y1 - y0)))
    # x ticks
    out.append('<g id="x-ticks" data-role="x-ticks">')
    for t in x_ticks:
        px = float(t["pixel"]) + ox
        if px < x0 + ox - 1 or px > x1 + ox + 1:
            continue
        out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#222222" '
                   'stroke-width="1.2"/>' % (_fmt(px), _fmt(y1 + oy), _fmt(px),
                                             _fmt(y1 + oy + ticklen)))
        out.append('<text x="%s" y="%s" text-anchor="middle" font-size="%d" '
                   'fill="#111111">%s</text>'
                   % (_fmt(px), _fmt(y1 + oy + ticklen + fs_tick * 1.05), fs_tick,
                      esc(t.get("label", ""))))
    out.append("</g>")
    # y ticks
    out.append('<g id="y-ticks" data-role="y-ticks">')
    for t in y_ticks:
        py = float(t["pixel"]) + oy
        if py < y0 + oy - 1 or py > y1 + oy + 1:
            continue
        out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#222222" '
                   'stroke-width="1.2"/>' % (_fmt(x0 + ox), _fmt(py),
                                             _fmt(x0 + ox - ticklen), _fmt(py)))
        out.append('<text x="%s" y="%s" text-anchor="end" font-size="%d" '
                   'fill="#111111">%s</text>'
                   % (_fmt(x0 + ox - ticklen - 4), _fmt(py + fs_tick * 0.35), fs_tick,
                      esc(t.get("label", ""))))
    out.append("</g>")
    # axis labels
    if x_label:
        out.append('<text id="x-axis-label" x="%s" y="%s" text-anchor="middle" '
                   'font-size="%d" fill="#111111" data-role="x-axis-label">%s</text>'
                   % (_fmt((x0 + x1) / 2.0 + ox),
                      _fmt(y1 + oy + ticklen + fs_tick * 1.35 + fs_label * 1.35),
                      fs_label, esc(x_label)))
    if y_label:
        lx = max(fs_label * 1.2, x0 + ox - ticklen - max_ylab - fs_label * 1.15)
        ly = (y0 + y1) / 2.0 + oy
        out.append('<text id="y-axis-label" x="%s" y="%s" text-anchor="middle" '
                   'font-size="%d" fill="#111111" data-role="y-axis-label" '
                   'transform="rotate(-90 %s %s)">%s</text>'
                   % (_fmt(lx), _fmt(ly), fs_label, _fmt(lx), _fmt(ly), esc(y_label)))
    out.append("</g>")

    # ---- series ---------------------------------------------------------------
    out.append('<g id="series" data-role="data-series">')
    barinfo = layout.get("bars") or []
    # group key for bars: center pixel rounded
    bar_base_label = layout.get("bar_groups") or {}
    for s in layout.get("series") or []:
        name = s.get("name", "series")
        color = s.get("color_hex") or "#1f77b4"
        typ = s.get("type") or "line"
        sid = "series-%d" % int(s.get("index", 0))
        want = s.get("kind") or ("bar" if typ == "bar" else "line")
        if want == "bar":
            for bi, b in enumerate(s.get("bars") or []):
                cx = b.get("center_px")
                wpx = b.get("width_px") or 8.0
                if cx is None:
                    cx = _px(calx, b.get("x_px_value", b.get("x")))
                if cx is None:
                    continue
                top_val = b.get("top_value", b.get("y"))
                base_val = b.get("base_value")
                top_px = _px(caly, top_val)
                if base_val is not None:
                    base_px = _px(caly, base_val)
                else:
                    base_px = _px(caly, 0.0)
                    if base_px is None or not (y0 - 1 <= base_px <= y1 + 1):
                        base_px = y1
                if top_px is None or base_px is None:
                    continue
                top_px = min(max(top_px, y0), y1)
                base_px = min(max(base_px, y0), y1)
                ry = min(top_px, base_px) + oy
                rh = max(0.6, abs(base_px - top_px))
                out.append('<rect class="data-bar" data-series="%s" data-role="bar" '
                           'data-index="%d" x="%s" y="%s" width="%s" height="%s" '
                           'fill="%s" fill-opacity="0.9" stroke="%s" stroke-width="0.8"/>'
                           % (esc(name), bi, _fmt(cx - wpx / 2.0 + ox), _fmt(ry),
                              _fmt(wpx), _fmt(rh), color, color))
            continue
        pts = s.get("points") or []
        pix = []
        for xv, yv in pts:
            if xt.get("scale") == "category":
                px = _category_px(xt, xv)
            else:
                px = _px(calx, xv)
            py = _px(caly, yv)
            if px is None or py is None:
                continue
            pix.append((px + ox, py + oy))
        if not pix:
            continue
        if typ == "scatter":
            out.append('<g class="series-points" data-series="%s" data-role="scatter" '
                       'fill="%s">' % (esc(name), color))
            for (px, py) in pix:
                out.append('<circle cx="%s" cy="%s" r="%s"/>'
                           % (_fmt(px), _fmt(py), _fmt(max(2.4, fs_tick * 0.22))))
            out.append("</g>")
        else:
            d = " ".join(("M" if i == 0 else "L") + _fmt(p[0]) + " " + _fmt(p[1])
                         for i, p in enumerate(pix))
            out.append('<path class="series-line" data-series="%s" data-role="data-object" '
                       'data-points="%d" d="%s" fill="none" stroke="%s" stroke-width="%s" '
                       'stroke-linejoin="round" stroke-linecap="round"/>'
                       % (esc(name), len(pix), d, color,
                          _fmt(max(1.4, min(W, H) * 0.0042))))
    out.append("</g>")

    # ---- legend -----------------------------------------------------------------
    entries = layout.get("legend_entries") or []
    if entries:
        loc = _legend_location(layout.get("legend_location"))
        row_h = fs_legend * 1.65
        sw = fs_legend * 2.1
        pad = max(6.0, fs_legend * 0.55)
        gap = max(4.0, fs_legend * 0.45)
        maxw = max([_text_width(e.get("name", ""), fs_legend) for e in entries] or [0.0])
        bw = pad * 2 + sw + gap + maxw
        bh = pad * 2 + row_h * len(entries)
        margin = 8.0
        if loc == "upper left":
            bx = x0 + ox + margin
            by = y0 + oy + margin
        elif loc == "lower left":
            bx = x0 + ox + margin
            by = y1 + oy - margin - bh
        elif loc == "lower right":
            bx = x1 + ox - margin - bw
            by = y1 + oy - margin - bh
        elif loc == "center right":
            bx = x1 + ox - margin - bw
            by = (y0 + y1) / 2.0 + oy - bh / 2.0
        else:
            bx = x1 + ox - margin - bw
            by = y0 + oy + margin
        # keep the legend inside the frame when possible
        bx = min(max(bx, x0 + ox + 2), max(x0 + ox + 2, x1 + ox - bw - 2))
        by = min(max(by, y0 + oy + 2), max(y0 + oy + 2, y1 + oy - bh - 2))
        out.append('<g id="legend" data-role="legend">')
        out.append('<rect x="%s" y="%s" width="%s" height="%s" fill="#ffffff" '
                   'fill-opacity="0.92" stroke="#c8c8c8" stroke-width="1"/>'
                   % (_fmt(bx), _fmt(by), _fmt(bw), _fmt(bh)))
        for i, e in enumerate(entries):
            cy = by + pad + row_h * (i + 0.5)
            sx = bx + pad
            color = e.get("color_hex") or "#1f77b4"
            if e.get("type") == "bar":
                out.append('<rect x="%s" y="%s" width="%s" height="%s" fill="%s"/>'
                           % (_fmt(sx), _fmt(cy - fs_legend * 0.32), _fmt(sw),
                              _fmt(fs_legend * 0.64), color))
            elif e.get("type") == "scatter":
                out.append('<circle cx="%s" cy="%s" r="%s" fill="%s"/>'
                           % (_fmt(sx + sw / 2.0), _fmt(cy), _fmt(fs_legend * 0.3), color))
            else:
                out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" '
                           'stroke-width="%s" stroke-linecap="round"/>'
                           % (_fmt(sx), _fmt(cy), _fmt(sx + sw), _fmt(cy), color,
                              _fmt(max(1.6, fs_legend * 0.16))))
            out.append('<text x="%s" y="%s" font-size="%d" fill="#111111">%s</text>'
                       % (_fmt(sx + sw + gap), _fmt(cy + fs_legend * 0.35), fs_legend,
                          esc(e.get("name", ""))))
        out.append("</g>")

    out.append("</svg>")
    return "\n".join(out) + "\n"


def _category_px(xt, xv):
    cats = xt.get("categories") or []
    ticks = xt.get("ticks") or []
    s = str(xv)
    for t in ticks:
        if str(t.get("label")) == s or str(t.get("value")) == s:
            return t.get("pixel")
    for i, c in enumerate(cats):
        if str(c) == s and i < len(ticks):
            return ticks[i].get("pixel")
    # numeric fallback: value is the index
    try:
        idx = int(round(float(s)))
        if 0 <= idx < len(ticks):
            return ticks[idx].get("pixel")
    except (TypeError, ValueError):
        pass
    return None


if __name__ == "__main__":
    demo = {
        "width": 640, "height": 420,
        "frame": {"x0": 80, "y0": 40, "x1": 600, "y1": 360},
        "calx": {"a": 0.01, "b": -0.0, "scale": "linear"},
        "caly": {"a": -0.01, "b": 5.0, "scale": "linear"},
        "x": {"label": "time (s)", "ticks": [
            {"value": v, "label": str(v), "pixel": 80 + v * 520 / 10.0}
            for v in range(0, 11, 2)]},
        "y": {"label": "signal", "ticks": [
            {"value": v, "label": str(v), "pixel": 360 - v * 320 / 5.0}
            for v in range(0, 6)]},
        "series": [{"name": "A", "index": 0, "color_hex": "#1f77b4", "type": "line",
                    "points": [(i * 0.1, 0.5 + 0.4 * math.sin(i * 0.3)) for i in range(101)]}],
        "legend_entries": [{"name": "A", "color_hex": "#1f77b4", "type": "line"}],
        "legend_location": "upper right",
    }
    print(render_svg(demo))
