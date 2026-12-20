#!/usr/bin/env python3
"""synthchart.py - draw synthetic curve charts (PNG fixtures) with stdlib only.

Used by selfcheck.py to produce known-ground-truth test images for the
digitizer (anti-aliased thick lines, bars, ticks, tick labels, legend swatches
and text, axis labels).  No Pillow / numpy required.

Everything is rendered onto an imgio.Raster; ``save_png`` writes the file.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import imgio  # noqa: E402

FONT = {
    "0": ["111", "101", "101", "101", "111"],
    "1": ["010", "110", "010", "010", "111"],
    "2": ["111", "001", "111", "100", "111"],
    "3": ["111", "001", "111", "001", "111"],
    "4": ["101", "101", "111", "001", "001"],
    "5": ["111", "100", "111", "001", "111"],
    "6": ["111", "100", "111", "101", "111"],
    "7": ["111", "001", "001", "001", "001"],
    "8": ["111", "101", "111", "101", "111"],
    "9": ["111", "101", "111", "001", "111"],
    ".": ["000", "000", "000", "000", "010"],
    "-": ["000", "000", "111", "000", "000"],
    "+": ["000", "010", "111", "010", "000"],
    "%": ["101", "001", "010", "100", "101"],
    "(": ["010", "100", "100", "100", "010"],
    ")": ["010", "001", "001", "001", "010"],
    "/": ["001", "001", "010", "100", "100"],
    "^": ["010", "101", "010", "000", "000"],
    " ": ["000", "000", "000", "000", "000"],
    "a": ["000", "000", "111", "101", "111"],
    "b": ["100", "100", "110", "101", "110"],
    "c": ["000", "000", "111", "100", "111"],
    "d": ["001", "001", "011", "101", "011"],
    "e": ["000", "000", "111", "110", "111"],
    "f": ["011", "010", "111", "010", "010"],
    "g": ["000", "111", "101", "111", "001"],
    "h": ["100", "100", "110", "101", "101"],
    "i": ["010", "000", "010", "010", "010"],
    "j": ["001", "000", "001", "001", "101"],
    "k": ["100", "101", "110", "101", "101"],
    "l": ["010", "010", "010", "010", "010"],
    "m": ["000", "000", "111", "111", "101"],
    "n": ["000", "000", "110", "101", "101"],
    "o": ["000", "000", "111", "101", "111"],
    "p": ["000", "110", "101", "110", "100"],
    "q": ["000", "011", "101", "011", "001"],
    "r": ["000", "000", "110", "100", "100"],
    "s": ["000", "000", "111", "100", "111"],
    "t": ["010", "111", "010", "010", "011"],
    "u": ["000", "000", "101", "101", "111"],
    "v": ["000", "000", "101", "101", "010"],
    "w": ["000", "000", "101", "111", "111"],
    "x": ["000", "101", "010", "101", "000"],
    "y": ["000", "101", "101", "111", "001"],
    "z": ["000", "111", "010", "100", "111"],
    ":": ["000", "010", "000", "010", "000"],
    "=": ["000", "111", "000", "111", "000"],
    "_": ["000", "000", "000", "000", "111"],
}
for _c, _rows in {
    "A": ["010", "101", "111", "101", "101"],
    "B": ["110", "101", "110", "101", "110"],
    "C": ["111", "100", "100", "100", "111"],
    "D": ["110", "101", "101", "101", "110"],
    "E": ["111", "100", "110", "100", "111"],
    "F": ["111", "100", "110", "100", "100"],
    "G": ["111", "100", "101", "101", "111"],
    "H": ["101", "101", "111", "101", "101"],
    "I": ["111", "010", "010", "010", "111"],
    "J": ["001", "001", "001", "101", "111"],
    "K": ["101", "101", "110", "101", "101"],
    "L": ["100", "100", "100", "100", "111"],
    "M": ["101", "111", "111", "101", "101"],
    "N": ["101", "111", "111", "111", "101"],
    "O": ["010", "101", "101", "101", "010"],
    "P": ["110", "101", "110", "100", "100"],
    "Q": ["010", "101", "101", "111", "011"],
    "R": ["110", "101", "110", "101", "101"],
    "S": ["111", "100", "111", "001", "111"],
    "T": ["111", "010", "010", "010", "010"],
    "U": ["101", "101", "101", "101", "111"],
    "V": ["101", "101", "101", "101", "010"],
    "W": ["101", "101", "111", "111", "101"],
    "X": ["101", "101", "010", "101", "101"],
    "Y": ["101", "101", "010", "010", "010"],
    "Z": ["111", "001", "010", "100", "111"],
}.items():
    FONT[_c] = _rows


def new_canvas(w, h, bg=(255, 255, 255)):
    rgb = bytearray(w * h * 3)
    r, g, b = bg
    rgb[0::3] = bytes([r]) * (w * h)
    rgb[1::3] = bytes([g]) * (w * h)
    rgb[2::3] = bytes([b]) * (w * h)
    return imgio.Raster(w, h, rgb, format="PNG", decoder="synthchart")


def _blend(r, x, y, color, alpha):
    if alpha <= 0.0:
        return
    if alpha > 1.0:
        alpha = 1.0
    if x < 0 or y < 0 or x >= r.width or y >= r.height:
        return
    i = (y * r.width + x) * 3
    inv = 1.0 - alpha
    r.rgb[i] = int(r.rgb[i] * inv + color[0] * alpha + 0.5)
    r.rgb[i + 1] = int(r.rgb[i + 1] * inv + color[1] * alpha + 0.5)
    r.rgb[i + 2] = int(r.rgb[i + 2] * inv + color[2] * alpha + 0.5)


def draw_line(r, pts, color, width=2.4):
    """Anti-aliased polyline (coverage from distance to sample centres)."""
    rad = width / 2.0
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        length = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(length / 0.4))
        for s in range(steps + 1):
            t = s / float(steps)
            cx = x0 + (x1 - x0) * t
            cy = y0 + (y1 - y0) * t
            xa = int(math.floor(cx - rad - 1))
            xb = int(math.ceil(cx + rad + 1))
            ya = int(math.floor(cy - rad - 1))
            yb = int(math.ceil(cy + rad + 1))
            for yy in range(ya, yb + 1):
                for xx in range(xa, xb + 1):
                    d = math.hypot(xx + 0.5 - cx, yy + 0.5 - cy)
                    cov = rad + 0.5 - d
                    if cov > 0:
                        _blend(r, xx, yy, color, min(1.0, cov))


def fill_rect(r, x0, y0, x1, y1, color):
    xa = max(0, int(round(x0)))
    xb = min(r.width - 1, int(round(x1)) - 1)
    ya = max(0, int(round(y0)))
    yb = min(r.height - 1, int(round(y1)) - 1)
    for y in range(ya, yb + 1):
        base = y * r.width * 3
        for x in range(xa, xb + 1):
            i = base + 3 * x
            r.rgb[i] = color[0]
            r.rgb[i + 1] = color[1]
            r.rgb[i + 2] = color[2]


def draw_rect_outline(r, x0, y0, x1, y1, color, width=1.5):
    draw_line(r, [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], color, width)


def draw_text(r, x, y, text, color=(30, 30, 30), scale=2, anchor="left"):
    text = str(text)
    cw = 4 * scale
    width = cw * len(text) - scale
    if anchor == "center":
        x = x - width / 2.0
    elif anchor == "right":
        x = x - width
    for ci, ch in enumerate(text):
        rows = FONT.get(ch) or FONT.get(ch.upper()) or FONT[" "]
        ox = int(round(x + ci * cw))
        oy = int(round(y))
        for ry, row in enumerate(rows):
            for rx, bit in enumerate(row):
                if bit == "1":
                    fill_rect(r, ox + rx * scale, oy + ry * scale,
                              ox + (rx + 1) * scale, oy + (ry + 1) * scale, color)


def text_width(text, scale=2):
    return 4 * scale * len(str(text)) - scale


def draw_axes(r, frame, xticks, yticks, xlabel="", ylabel="", dark=(40, 40, 40),
              tick_len=5, font_scale=2, spine_width=1.6, title=None):
    """Draw the frame + ticks (xticks/yticks: list of (pixel, label))."""
    x0, y0, x1, y1 = frame["x0"], frame["y0"], frame["x1"], frame["y1"]
    draw_rect_outline(r, x0, y0, x1, y1, dark, spine_width)
    for (px, lab) in xticks:
        draw_line(r, [(px, y1), (px, y1 + tick_len)], dark, 1.3)
        draw_text(r, px, y1 + tick_len + 4, lab, dark, font_scale, "center")
    for (py, lab) in yticks:
        draw_line(r, [(x0 - tick_len, py), (x0, py)], dark, 1.3)
        draw_text(r, x0 - tick_len - 5, py - 5 * font_scale / 2.0, lab, dark,
                  font_scale, "right")
    if xlabel:
        draw_text(r, (x0 + x1) / 2.0, y1 + tick_len + 14 + 7 * font_scale, xlabel, dark,
                  font_scale, "center")
    if ylabel:
        # vertical: draw rotated character by character
        ty = (y0 + y1) / 2.0 + text_width(ylabel, font_scale) / 2.0
        tx = x0 - tick_len - 10 - 14 * font_scale
        for ch in ylabel:
            draw_text(r, tx, ty, ch, dark, font_scale, "left")
            ty -= 4 * font_scale
    if title:
        draw_text(r, (x0 + x1) / 2.0, max(6, y0 - 22), title, dark, font_scale, "center")


def draw_legend(r, x, y, entries, font_scale=2, row_h=20, swatch=24):
    """entries: list of (name, color).  Draws swatch + text."""
    for i, (name, col) in enumerate(entries):
        cy = y + i * row_h + row_h / 2.0
        draw_line(r, [(x, cy), (x + swatch, cy)], col, 2.4)
        draw_text(r, x + swatch + 6, cy - 5 * font_scale / 2.0, name, (30, 30, 30),
                  font_scale, "left")


def save_png_rgba(path, r, transparent=(255, 255, 255)):
    """Write an RGBA PNG whose background is fully transparent (alpha=0).

    The RGB channels keep the drawn colours, so decoding with alpha dropped
    would give a meaningful image too - but a correct decoder composites the
    transparent pixels onto white.
    """
    import struct
    import zlib
    w, h = r.width, r.height
    raw = bytearray()
    rgb = r.rgb
    for y in range(h):
        raw.append(0)
        base = y * w * 3
        for x in range(w):
            i = base + 3 * x
            rr, gg, bb = rgb[i], rgb[i + 1], rgb[i + 2]
            if rr == transparent[0] and gg == transparent[1] and bb == transparent[2]:
                raw += bytes((rr, gg, bb, 0))
            else:
                raw += bytes((rr, gg, bb, 255))

    def chunk(tag, payload):
        c = struct.pack(">I", len(payload)) + tag + payload
        return c + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    data = (imgio.PNG_SIG
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(data)


if __name__ == "__main__":
    r = new_canvas(600, 420)
    frame = {"x0": 80, "y0": 40, "x1": 560, "y1": 360}
    xt = [(80 + (v / 10.0) * 480, str(v)) for v in range(0, 11, 2)]
    yt = [(360 - (v / 100.0) * 320, str(v)) for v in range(0, 101, 20)]
    draw_axes(r, frame, xt, yt, "time", "signal")
    pts = [(80 + i / 100.0 * 480, 360 - (20 + 50 * math.sin(i / 100.0 * 6)) / 100.0 * 320)
           for i in range(101)]
    draw_line(r, pts, (31, 119, 180), 2.4)
    imgio.save_png("synth_demo.png", r)
    print("wrote synth_demo.png")
