#!/usr/bin/env python3
"""selfcheck.py - end-to-end synthetic verification of the curve digitizer.

Builds synthetic curve charts with known ground truth (pure stdlib PNG
fixtures), runs the real pipeline, and checks:

  A. linear line chart, two series, legend inside the plot
  B. log-scale y axis (ticks 1..1000)
  C. grouped vertical bar chart with categorical x
  D. height_fraction y axis (fraction of the plot frame height)
  E. metadata variants (flat keys, pixel tick pairs, dict ticks) parse
  F. degraded path: missing image still writes result.json + data.csv + SVG
  G. CLI entry:  python3 digitize.py <image> <meta> <outdir>
  H. SVG editability: <text> labels, vector data objects, no embedded raster
  I. determinism: two runs produce identical data.csv

Usage:  python3 scripts/selfcheck.py [--work DIR] [--keep]
Exit code 0 = all checks passed.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import imgio       # noqa: E402
import synthchart  # noqa: E402
import digitlib    # noqa: E402

CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append({"name": name, "ok": bool(cond), "detail": str(detail)})
    print(("  PASS  " if cond else "  FAIL  ") + name + (("  [" + str(detail) + "]") if detail else ""))
    return bool(cond)


def _hex(c):
    return "#%02x%02x%02x" % tuple(c)


def _px_lin(frame, lo, hi, which):
    def f(v):
        if which == "x":
            return frame["x0"] + (v - lo) / float(hi - lo) * (frame["x1"] - frame["x0"])
        return frame["y1"] - (v - lo) / float(hi - lo) * (frame["y1"] - frame["y0"])
    return f


def _px_log(frame, lo_exp, hi_exp):
    def f(v):
        z = math.log10(v)
        return frame["y1"] - (z - lo_exp) / float(hi_exp - lo_exp) * (frame["y1"] - frame["y0"])
    return f


def _read_csv(path):
    rows = []
    with open(path, "r", encoding="utf-8") as fh:
        rd = csv.reader(fh)
        header = next(rd)
        for r in rd:
            if len(r) >= 3:
                rows.append((r[0], r[1], r[2]))
    return header, rows


def _rows_by_series(rows):
    out = {}
    for s, x, y in rows:
        try:
            xv = float(x)
        except ValueError:
            xv = x
        out.setdefault(s, []).append((xv, float(y)))
    return out


def _num_rows_by_series(rows):
    out = {}
    for s, x, y in rows:
        out.setdefault(s, []).append((float(x), float(y)))
    return out


# ---------------------------------------------------------------------------
# case builders
# ---------------------------------------------------------------------------

def build_line_case(case_dir, case_id="selfcheck-line"):
    in_dir = case_dir / "input"
    in_dir.mkdir(parents=True, exist_ok=True)
    W, H = 900, 640
    frame = {"x0": 120.0, "y0": 70.0, "x1": 850.0, "y1": 560.0}
    r = synthchart.new_canvas(W, H)
    xt = _px_lin(frame, 0, 10, "x")
    yt = _px_lin(frame, 0, 100, "y")

    def fa(x):
        return 12 + 3.5 * x

    def fb(x):
        return 88 - 4.0 * x + 6.0 * math.sin(1.3 * x)

    xs = [i * 10.0 / 160 for i in range(161)]
    ca = (31, 119, 180)
    cb = (214, 39, 40)
    synthchart.draw_line(r, [(xt(x), yt(fa(x))) for x in xs], ca, 2.4)
    synthchart.draw_line(r, [(xt(x), yt(fb(x))) for x in xs], cb, 2.4)
    synthchart.draw_axes(r, frame,
                         [(xt(v), str(v)) for v in range(0, 11, 2)],
                         [(yt(v), str(v)) for v in range(0, 101, 20)],
                         xlabel="time (s)", ylabel="signal")
    synthchart.draw_legend(r, 700, 86, [("A", ca), ("B", cb)])
    imgio.save_png(str(in_dir / "figure.png"), r)
    meta = {
        "case_id": case_id,
        "x_axis": {"label": "time (s)", "scale": "linear",
                   "ticks": [0, 2, 4, 6, 8, 10], "range": [0, 10]},
        "y_axis": {"label": "signal", "scale": "linear",
                   "ticks": [0, 20, 40, 60, 80, 100], "range": [0, 100]},
        "series": [{"name": "A", "color": _hex(ca), "type": "line"},
                   {"name": "B", "color": _hex(cb), "type": "line"}],
    }
    (in_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
    return {"input": in_dir, "truth": {"A": fa, "B": fb}, "frame": frame}


def build_log_case(case_dir, case_id="selfcheck-log"):
    in_dir = case_dir / "input"
    in_dir.mkdir(parents=True, exist_ok=True)
    W, H = 900, 640
    frame = {"x0": 120.0, "y0": 70.0, "x1": 850.0, "y1": 560.0}
    r = synthchart.new_canvas(W, H)
    xt = _px_lin(frame, 0, 6, "x")
    yt = _px_log(frame, 0.0, 3.0)

    def fa(x):
        return 2.0 * 10 ** (0.4 * x)

    def fb(x):
        return 900.0 * 10 ** (-0.3 * x) + 1.5

    xs = [i * 6.0 / 160 for i in range(161)]
    ca = (44, 160, 44)
    cb = (148, 103, 189)
    synthchart.draw_line(r, [(xt(x), yt(fa(x))) for x in xs], ca, 2.4)
    synthchart.draw_line(r, [(xt(x), yt(fb(x))) for x in xs], cb, 2.4)
    synthchart.draw_axes(r, frame,
                         [(xt(v), str(v)) for v in range(0, 7)],
                         [(yt(v), str(v)) for v in (1, 10, 100, 1000)],
                         xlabel="dose", ylabel="response")
    synthchart.draw_legend(r, 690, 90, [("A", ca), ("B", cb)])
    imgio.save_png(str(in_dir / "figure.png"), r)
    meta = {
        "case_id": case_id,
        "x_axis": {"label": "dose", "scale": "linear",
                   "ticks": [0, 1, 2, 3, 4, 5, 6], "range": [0, 6]},
        "y_axis": {"label": "response", "scale": "log",
                   "ticks": [1, 10, 100, 1000], "range": [1, 1000]},
        "series": [{"name": "A", "color": _hex(ca), "type": "line"},
                   {"name": "B", "color": _hex(cb), "type": "line"}],
    }
    (in_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
    return {"input": in_dir, "truth": {"A": fa, "B": fb}, "frame": frame}


def build_bar_case(case_dir, case_id="selfcheck-bar"):
    in_dir = case_dir / "input"
    in_dir.mkdir(parents=True, exist_ok=True)
    W, H = 900, 640
    frame = {"x0": 120.0, "y0": 70.0, "x1": 850.0, "y1": 560.0}
    r = synthchart.new_canvas(W, H)
    yt = _px_lin(frame, 0, 10, "y")
    cats = ["A", "B", "C", "D"]
    centers = [frame["x0"] + (i + 0.5) * (frame["x1"] - frame["x0"]) / len(cats)
               for i in range(len(cats))]
    vals = {"S1": [5.0, 8.0, 4.0, 9.0], "S2": [3.0, 6.0, 7.0, 2.0]}
    colors = {"S1": (44, 160, 44), "S2": (255, 127, 14)}
    bw = 34.0
    gap = 8.0
    for si, name in enumerate(["S1", "S2"]):
        for ci, cx in enumerate(centers):
            off = (si - 0.5) * (bw + gap)
            x0 = cx + off - bw / 2.0
            synthchart.fill_rect(r, x0, yt(vals[name][ci]), x0 + bw, frame["y1"] + 1,
                                 colors[name])
    synthchart.draw_axes(r, frame,
                         [(centers[i], cats[i]) for i in range(len(cats))],
                         [(yt(v), str(v)) for v in range(0, 11, 2)],
                         xlabel="group", ylabel="score")
    synthchart.draw_legend(r, 130, 76, [("S1", colors["S1"]), ("S2", colors["S2"])])
    imgio.save_png(str(in_dir / "figure.png"), r)
    meta = {
        "case_id": case_id,
        "chart_type": "bar",
        "x_axis": {"label": "group", "scale": "categorical",
                   "categories": cats},
        "y_axis": {"label": "score", "scale": "linear",
                   "ticks": [0, 2, 4, 6, 8, 10], "range": [0, 10]},
        "series": [{"name": "S1", "color": _hex(colors["S1"]), "type": "bar"},
                   {"name": "S2", "color": _hex(colors["S2"]), "type": "bar"}],
    }
    (in_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
    return {"input": in_dir, "truth": {"values": vals, "categories": cats}}


def build_fraction_case(case_dir, case_id="selfcheck-fraction"):
    in_dir = case_dir / "input"
    in_dir.mkdir(parents=True, exist_ok=True)
    W, H = 900, 640
    frame = {"x0": 120.0, "y0": 70.0, "x1": 850.0, "y1": 560.0}
    r = synthchart.new_canvas(W, H)
    xt = _px_lin(frame, 0, 10, "x")
    yt = _px_lin(frame, 0.0, 1.0, "y")

    def fa(x):
        return 0.2 + 0.06 * x

    def fb(x):
        return 0.8 - 0.05 * x

    xs = [i * 10.0 / 140 for i in range(141)]
    ca = (23, 190, 207)
    cb = (188, 189, 34)
    synthchart.draw_line(r, [(xt(x), yt(fa(x))) for x in xs], ca, 2.4)
    synthchart.draw_line(r, [(xt(x), yt(fb(x))) for x in xs], cb, 2.4)
    synthchart.draw_axes(r, frame,
                         [(xt(v), str(v)) for v in range(0, 11, 2)],
                         [(yt(v), str(v)) for v in (0, 0.25, 0.5, 0.75, 1.0)],
                         xlabel="x", ylabel="fraction")
    synthchart.draw_legend(r, 700, 86, [("P", ca), ("Q", cb)])
    imgio.save_png(str(in_dir / "figure.png"), r)
    meta = {
        "case_id": case_id,
        "x_axis": {"label": "x", "scale": "linear",
                   "ticks": [0, 2, 4, 6, 8, 10], "range": [0, 10]},
        "y_axis": {"label": "fraction", "scale": "height_fraction"},
        "series": [{"name": "P", "color": _hex(ca), "type": "line"},
                   {"name": "Q", "color": _hex(cb), "type": "line"}],
    }
    (in_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
    return {"input": in_dir, "truth": {"P": fa, "Q": fb}, "frame": frame}




def _dashed_polyline(r, pts, color, width, dash=9.0, gap=6.0):
    """Draw a dashed polyline along the arc length of pts."""
    import math as _m
    dist_left = dash
    drawing = True
    prev = pts[0]
    for nxt in pts[1:]:
        seg = _m.hypot(nxt[0] - prev[0], nxt[1] - prev[1])
        t = 0.0
        while t < seg:
            step_left = (dist_left if drawing else gap) - 0.0
            # advance to the end of the current state
            step = (seg - t)
            piece = None
            while step > 0 and dist_left <= step:
                t += dist_left
                step = seg - t
                if drawing:
                    # finish dash: draw the piece from previous dash start to here
                    piece = True
                else:
                    piece = False
                drawing = not drawing
                dist_left = dash if drawing else gap
                break
            if t >= seg:
                if drawing:
                    pass
                break
            # partial advance remaining distance within state
            adv = min(dist_left, seg - t)
            t += adv
            dist_left -= adv
            if t >= seg:
                break
            # crossing state boundary at t
    # fallback simple implementation: sample arc length and draw dash pieces
    import math as _m2
    samples = []
    acc = 0.0
    prev = pts[0]
    samples.append((0.0, prev[0], prev[1]))
    for nxt in pts[1:]:
        acc += _m2.hypot(nxt[0] - prev[0], nxt[1] - prev[1])
        samples.append((acc, nxt[0], nxt[1]))
        prev = nxt
    total = acc
    s0 = 0.0
    while s0 < total:
        s1 = min(total, s0 + dash)
        piece = []
        for (sa, xa, ya), (sb, xb, yb) in zip(samples[:-1], samples[1:]):
            if sb < s0 or sa > s1:
                continue
            # interpolate endpoints
            def interp(sv):
                tt = 0.0 if sb == sa else (sv - sa) / (sb - sa)
                return (xa + (xb - xa) * tt, ya + (yb - ya) * tt)
            a = interp(max(s0, sa))
            b = interp(min(s1, sb))
            if not piece:
                piece.append(a)
            piece.append(b)
        if len(piece) >= 2:
            synthchart.draw_line(r, piece, color, width)
        s0 = s1 + gap


def build_despine_case(case_dir, case_id="selfcheck-despine"):
    in_dir = case_dir / "input"
    in_dir.mkdir(parents=True, exist_ok=True)
    W, H = 900, 600
    frame = {"x0": 110.0, "y0": 60.0, "x1": 850.0, "y1": 520.0}
    r = synthchart.new_canvas(W, H)
    xt = _px_lin(frame, 0, 10, "x")
    yt = _px_lin(frame, 0, 100, "y")
    dark = (35, 35, 35)
    # grid lines (dark enough to be confusable with a black series)
    for v in range(20, 101, 20):
        synthchart.draw_line(r, [(frame["x0"], yt(v)), (frame["x1"], yt(v))],
                             (140, 140, 140), 1.0)
    # despined axes: only left + bottom spines
    synthchart.draw_line(r, [(frame["x0"], frame["y0"]), (frame["x0"], frame["y1"])], dark, 1.6)
    synthchart.draw_line(r, [(frame["x0"], frame["y1"]), (frame["x1"], frame["y1"])], dark, 1.6)
    # inward tick marks + labels
    for v in range(0, 11, 2):
        px = xt(v)
        synthchart.draw_line(r, [(px, frame["y1"]), (px, frame["y1"] - 6)], dark, 1.3)
        synthchart.draw_text(r, px, frame["y1"] + 10, str(v), dark, 2, "center")
    for v in range(0, 101, 20):
        py = yt(v)
        synthchart.draw_line(r, [(frame["x0"], py), (frame["x0"] + 6, py)], dark, 1.3)
        synthchart.draw_text(r, frame["x0"] - 9, py - 5, str(v), dark, 2, "right")
    synthchart.draw_text(r, (frame["x0"] + frame["x1"]) / 2, frame["y1"] + 36, "time", dark, 2, "center")

    def fk(x):
        return 25 + 4.0 * x

    def fd(x):
        return 80 - 3.0 * x + 4.0 * math.sin(x)

    xs = [i * 10.0 / 200 for i in range(201)]
    cb = (31, 119, 180)
    synthchart.draw_line(r, [(xt(x), yt(fk(x))) for x in xs], (0, 0, 0), 2.2)
    _dashed_polyline(r, [(xt(x), yt(fd(x))) for x in xs], cb, 2.4)
    synthchart.draw_legend(r, 150, 76, [("K", (0, 0, 0)), ("D", cb)])
    imgio.save_png(str(in_dir / "figure.png"), r)
    meta = {
        "case_id": case_id,
        "x_axis": {"label": "time", "scale": "linear",
                   "ticks": [0, 2, 4, 6, 8, 10], "range": [0, 10]},
        "y_axis": {"label": "signal", "scale": "linear",
                   "ticks": [0, 20, 40, 60, 80, 100], "range": [0, 100]},
        "series": [{"name": "K", "color": "#000000", "type": "line"},
                   {"name": "D", "color": _hex(cb), "type": "line"}],
    }
    (in_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
    return {"input": in_dir, "truth": {"K": fk, "D": fd}}


def build_scatter_case(case_dir, case_id="selfcheck-scatter"):
    in_dir = case_dir / "input"
    in_dir.mkdir(parents=True, exist_ok=True)
    W, H = 900, 600
    frame = {"x0": 110.0, "y0": 60.0, "x1": 850.0, "y1": 520.0}
    r = synthchart.new_canvas(W, H)
    xt = _px_lin(frame, 0, 10, "x")
    yt = _px_lin(frame, 0, 100, "y")
    dark = (35, 35, 35)
    synthchart.draw_axes(r, frame,
                         [(xt(v), str(v)) for v in range(0, 11, 2)],
                         [(yt(v), str(v)) for v in range(0, 101, 20)],
                         xlabel="x", ylabel="y")
    ca = (214, 39, 40)
    pts = []
    for i in range(13):
        x = 0.4 + i * 0.75
        y = 40 + 22 * math.sin(x * 0.8)
        pts.append((x, y))
        cx, cy = xt(x), yt(y)
        # filled circle marker via many short lines
        for k in range(24):
            ang = 2 * math.pi * k / 24.0
            synthchart.draw_line(r, [(cx + 3.6 * math.cos(ang), cy + 3.6 * math.sin(ang)),
                                     (cx - 3.6 * math.cos(ang), cy - 3.6 * math.sin(ang))],
                                 ca, 1.6)
    synthchart.draw_legend(r, 700, 80, [("S", ca)])
    imgio.save_png(str(in_dir / "figure.png"), r)
    meta = {
        "case_id": case_id,
        "x_axis": {"label": "x", "scale": "linear",
                   "ticks": [0, 2, 4, 6, 8, 10], "range": [0, 10]},
        "y_axis": {"label": "y", "scale": "linear",
                   "ticks": [0, 20, 40, 60, 80, 100], "range": [0, 100]},
        "series": [{"name": "S", "color": _hex(ca), "type": "scatter"}],
    }
    (in_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
    return {"input": in_dir, "truth": pts}


def build_stack_case(case_dir, case_id="selfcheck-stack"):
    in_dir = case_dir / "input"
    in_dir.mkdir(parents=True, exist_ok=True)
    W, H = 900, 600
    frame = {"x0": 110.0, "y0": 60.0, "x1": 850.0, "y1": 520.0}
    r = synthchart.new_canvas(W, H)
    yt = _px_lin(frame, 0, 8, "y")
    cats = ["A", "B", "C"]
    centers = [frame["x0"] + (i + 0.5) * (frame["x1"] - frame["x0"]) / len(cats)
               for i in range(len(cats))]
    vals = {"S1": [2.0, 3.0, 1.5], "S2": [3.0, 2.0, 4.0]}
    colors = {"S1": (148, 103, 189), "S2": (140, 86, 75)}
    bw = 46.0
    for ci, cx in enumerate(centers):
        base = 0.0
        for name in ["S1", "S2"]:
            v = vals[name][ci]
            synthchart.fill_rect(r, cx - bw / 2.0, yt(base + v), cx + bw / 2.0,
                                 yt(base), colors[name])
            base += v
    synthchart.draw_axes(r, frame,
                         [(centers[i], cats[i]) for i in range(len(cats))],
                         [(yt(v), str(v)) for v in range(0, 9, 1)],
                         xlabel="group", ylabel="count")
    synthchart.draw_legend(r, 690, 80, [("S1", colors["S1"]), ("S2", colors["S2"])])
    imgio.save_png(str(in_dir / "figure.png"), r)
    meta = {
        "case_id": case_id,
        "chart_type": "bar",
        "stacked": True,
        "x_axis": {"label": "group", "scale": "category", "categories": cats},
        "y_axis": {"label": "count", "scale": "linear",
                   "ticks": [0, 1, 2, 3, 4, 5, 6, 7, 8], "range": [0, 8]},
        "series": [{"name": "S1", "color": _hex(colors["S1"]), "type": "bar"},
                   {"name": "S2", "color": _hex(colors["S2"]), "type": "bar"}],
    }
    (in_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
    return {"input": in_dir, "truth": {"values": vals, "categories": cats}}


def build_noticks_case(case_dir, case_id="selfcheck-noticks"):
    in_dir = case_dir / "input"
    in_dir.mkdir(parents=True, exist_ok=True)
    W, H = 900, 600
    frame = {"x0": 100.0, "y0": 60.0, "x1": 820.0, "y1": 500.0}
    r = synthchart.new_canvas(W, H, bg=(242, 242, 242))
    xt = _px_lin(frame, 0, 4, "x")
    yt = _px_lin(frame, 0, 50, "y")
    dark = (30, 30, 30)
    synthchart.draw_line(r, [(frame["x0"], frame["y0"]), (frame["x0"], frame["y1"])], dark, 1.6)
    synthchart.draw_line(r, [(frame["x0"], frame["y1"]), (frame["x1"], frame["y1"])], dark, 1.6)
    ca = (44, 160, 44)

    def f(x):
        return 5 + 10.0 * x

    xs = [i * 4.0 / 80 for i in range(81)]
    synthchart.draw_line(r, [(xt(x), yt(f(x))) for x in xs], ca, 2.6)
    synthchart.draw_text(r, (frame["x0"] + frame["x1"]) / 2, frame["y1"] + 30, "x", dark, 2, "center")
    imgio.save_png(str(in_dir / "figure.png"), r)
    meta = {
        "case_id": case_id,
        "x_axis": {"label": "x", "scale": "linear", "ticks": [0, 1, 2, 3, 4],
                   "range": [0, 4]},
        "y_axis": {"label": "y", "scale": "linear",
                   "ticks": [0, 10, 20, 30, 40, 50], "range": [0, 50]},
        "series": [{"name": "G", "color": _hex(ca), "type": "line"}],
    }
    (in_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
    return {"input": in_dir, "truth": f}


# ---------------------------------------------------------------------------
# SVG / result helpers
# ---------------------------------------------------------------------------

def svg_stats(svg_path):
    txt = Path(svg_path).read_text(encoding="utf-8")
    root = ET.fromstring(txt)
    ns = "{http://www.w3.org/2000/svg}"
    texts = root.findall(".//" + ns + "text")
    images = root.findall(".//" + ns + "image")
    paths = root.findall(".//" + ns + "path")
    rects = root.findall(".//" + ns + "rect")
    circles = root.findall(".//" + ns + "circle")
    lines = root.findall(".//" + ns + "line")
    return {
        "texts": [("".join(t.itertext())) for t in texts],
        "n_text": len(texts), "n_image": len(images), "n_path": len(paths),
        "n_rect": len(rects), "n_circle": len(circles), "n_line": len(lines),
        "has_raster": ("<image" in txt) or ("data:image" in txt),
        "text": txt,
    }


def run_pipeline(image, meta, out_dir, work_dir, overrides=None, input_dir=None,
                 options=None):
    return digitlib.run_digitize(image_path=str(image), meta_path=str(meta),
                                 out_dir=str(out_dir), work_dir=str(work_dir),
                                 overrides_path=str(overrides) if overrides else None,
                                 input_dir=str(input_dir) if input_dir else None,
                                 options=options)


def check_common(tag, out, work, case_id):
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    rep = json.loads((out / "digitize_report.json").read_text(encoding="utf-8"))
    check(tag + ": result.json has case_id", res.get("case_id") == case_id, res.get("case_id"))
    check(tag + ": result.json maps data_csv", res.get("data_csv") == "data.csv", res.get("data_csv"))
    check(tag + ": result.json maps figure_svg", res.get("figure_svg") == "figure.svg",
          res.get("figure_svg"))
    svg = svg_stats(out / "figure.svg")
    check(tag + ": SVG has <text> labels", svg["n_text"] >= 6, svg["n_text"])
    check(tag + ": SVG has no embedded raster", svg["n_image"] == 0 and not svg["has_raster"])
    check(tag + ": SVG has vector data objects",
          (svg["n_path"] + svg["n_rect"]) >= 2, (svg["n_path"], svg["n_rect"]))
    check(tag + ": result status completed", res.get("status") == "completed", res.get("status"))
    check(tag + ": report lists series", len(rep.get("series") or []) >= 1)
    return res, rep, svg


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=str(ROOT / "selfcheck_work"))
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    work = Path(a.work)
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    print("selfcheck work dir:", work)

    # ---------------- A. linear line chart ----------------------------------
    print("\n[A] linear line chart")
    cd = work / "case_line"
    info = build_line_case(cd)

    # CLI entry test on the first case (subprocess)
    out_a = cd / "output"; wk_a = cd / "work"
    cp = subprocess.run([sys.executable, str(ROOT / "digitize.py"),
                         str(info["input"] / "figure.png"),
                         str(info["input"] / "meta.json"), str(out_a),
                         "--work", str(wk_a), "--input", str(info["input"])],
                        capture_output=True, text=True)
    check("A: CLI exit code 0", cp.returncode == 0, cp.returncode)
    check("A: CLI wrote outputs",
          all((out_a / f).exists() for f in ("data.csv", "figure.svg", "result.json",
                                             "digitize_report.json")))
    if cp.returncode != 0:
        print(cp.stdout[-2000:], cp.stderr[-2000:])
    res, rep, svg = check_common("A", out_a, wk_a, "selfcheck-line")
    header, rows = _read_csv(out_a / "data.csv")
    check("A: csv header is series,x,y", header == ["series", "x", "y"], header)
    rs = _num_rows_by_series(rows)
    check("A: both series present", set(rs.keys()) == {"A", "B"}, sorted(rs.keys()))
    for name, fn in info["truth"].items():
        pts = rs.get(name, [])
        errs = [abs(y - fn(x)) for x, y in pts]
        mx = max(errs) if errs else 1e9
        check("A: %s y within 1.6 of truth" % name, len(pts) >= 30 and mx <= 1.6,
              "n=%d maxerr=%.3f" % (len(pts), mx))
        check("A: %s x spans [0,10]" % name, pts and min(p[0] for p in pts) < 0.1
              and max(p[0] for p in pts) > 9.9)
    check("A: calibration uses detected ticks",
          (rep.get("calibration") or {}).get("x", {}).get("method") == "detected_ticks",
          (rep.get("calibration") or {}).get("x", {}).get("method"))
    check("A: y calibration detected ticks",
          (rep.get("calibration") or {}).get("y", {}).get("method") == "detected_ticks",
          (rep.get("calibration") or {}).get("y", {}).get("method"))
    check("A: legend swatches excluded (no spurious points)",
          rep.get("legend_boxes") and len(rep.get("legend_boxes")) >= 1,
          rep.get("legend_boxes"))
    check("A: SVG text includes axis labels",
          any("time (s)" in t for t in svg["texts"]) and any("signal" in t for t in svg["texts"]),
          svg["texts"][:8])
    check("A: SVG has one path per series",
          svg["text"].count('class="series-line"') == 2,
          svg["text"].count('class="series-line"'))
    check("A: diagnostic overlay written", (wk_a / "diagnostic_overlay.png").exists())
    # determinism
    out_a2 = cd / "output2"; wk_a2 = cd / "work2"
    run_pipeline(info["input"] / "figure.png", info["input"] / "meta.json", out_a2, wk_a2)
    check("A: deterministic data.csv",
          (out_a / "data.csv").read_bytes() == (out_a2 / "data.csv").read_bytes())

    # ---------------- B. log y axis -----------------------------------------
    print("\n[B] log-scale y axis")
    cd = work / "case_log"
    info = build_log_case(cd)
    out_b = cd / "output"; wk_b = cd / "work"
    run_pipeline(info["input"] / "figure.png", info["input"] / "meta.json", out_b, wk_b)
    res, rep, svg = check_common("B", out_b, wk_b, "selfcheck-log")
    header, rows = _read_csv(out_b / "data.csv")
    rs = _num_rows_by_series(rows)
    for name, fn in info["truth"].items():
        pts = rs.get(name, [])
        errs = []
        for x, y in pts:
            t = fn(x)
            if t > 0 and y > 0:
                errs.append(abs(math.log10(y) - math.log10(t)))
        mx = max(errs) if errs else 1e9
        check("B: %s log10(y) within 0.025 of truth" % name, len(pts) >= 30 and mx <= 0.025,
              "n=%d maxerr=%.4f" % (len(pts), mx))
    check("B: y calibration uses log scale and detected ticks",
          (rep.get("calibration") or {}).get("y", {}).get("scale") == "log"
          and (rep.get("calibration") or {}).get("y", {}).get("method") == "detected_ticks",
          (rep.get("calibration") or {}).get("y"))
    check("B: SVG y tick labels use powers of ten",
          any("10⁰" in t or "10³" in t for t in svg["texts"]),
          [t for t in svg["texts"] if "10" in t][:6])

    # ---------------- C. grouped bar chart ----------------------------------
    print("\n[C] grouped vertical bar chart (categorical x)")
    cd = work / "case_bar"
    info = build_bar_case(cd)
    out_c = cd / "output"; wk_c = cd / "work"
    run_pipeline(info["input"] / "figure.png", info["input"] / "meta.json", out_c, wk_c)
    res, rep, svg = check_common("C", out_c, wk_c, "selfcheck-bar")
    header, rows = _read_csv(out_c / "data.csv")
    cats = info["truth"]["categories"]
    vals = info["truth"]["values"]
    got = {}
    for s, x, y in rows:
        got.setdefault(s, {})[x] = float(y)
    for s in vals:
        ok = True
        detail = []
        for ci, c in enumerate(cats):
            v = got.get(s, {}).get(c)
            if v is None or abs(v - vals[s][ci]) > 0.3:
                ok = False
            detail.append("%s:%s" % (c, None if v is None else round(v, 2)))
        check("C: %s bar values within 0.3" % s, ok, " ".join(detail))
    check("C: 8 bar rows", len(rows) == 8, len(rows))
    check("C: SVG has 8 <rect class=data-bar>",
          svg["text"].count('class="data-bar"') == 8,
          svg["text"].count('class="data-bar"'))
    check("C: x axis categorical in report",
          (rep.get("calibration") or {}).get("x", {}).get("scale") == "category",
          (rep.get("calibration") or {}).get("x"))
    check("C: SVG has category tick labels",
          all(any(t == c for t in svg["texts"]) for c in cats), svg["texts"][:20])

    # ---------------- D. height_fraction y ----------------------------------
    print("\n[D] height_fraction y axis")
    cd = work / "case_fraction"
    info = build_fraction_case(cd)
    out_d = cd / "output"; wk_d = cd / "work"
    run_pipeline(info["input"] / "figure.png", info["input"] / "meta.json", out_d, wk_d)
    res, rep, svg = check_common("D", out_d, wk_d, "selfcheck-fraction")
    header, rows = _read_csv(out_d / "data.csv")
    rs = _num_rows_by_series(rows)
    for name, fn in info["truth"].items():
        pts = rs.get(name, [])
        errs = [abs(y - fn(x)) for x, y in pts]
        mx = max(errs) if errs else 1e9
        check("D: %s fraction within 0.012 of truth" % name, len(pts) >= 30 and mx <= 0.012,
              "n=%d maxerr=%.4f" % (len(pts), mx))
    check("D: y calibration method height_fraction_frame",
          (rep.get("calibration") or {}).get("y", {}).get("method") == "height_fraction_frame",
          (rep.get("calibration") or {}).get("y"))

    # ---------------- E. meta parser variants --------------------------------
    print("\n[E] meta parser variants")
    import metaspec
    # flat keys
    m1 = {"case_id": "flat", "x_label": "Time (s)", "x_scale": "linear",
          "x_ticks": [0, 5, 10], "x_range": [0, 10], "y_label": "Intensity",
          "y_scale": "log", "y_ticks": [1, 10, 100], "chart_type": "line",
          "series": [{"name": "Ctrl", "color": "#1f77b4", "type": "line"}]}
    s1 = metaspec.parse_meta(m1)
    check("E1: flat keys x label/ticks/range",
          s1["x"]["label"] == "Time (s)" and s1["x"]["ticks"] == [0.0, 5.0, 10.0]
          and s1["x"]["range"] == [0.0, 10.0], (s1["x"]["label"], s1["x"]["ticks"], s1["x"]["range"]))
    check("E1: flat y log scale", s1["y"]["scale"] == "log", s1["y"]["scale"])
    check("E1: series parsed", len(s1["series"]) == 1 and s1["series"][0]["name"] == "Ctrl")
    # tick pairs + dict mapping + string labels
    m2 = {"case_id": "pairs", "x": {"axis": "x", "label": "x", "scale": "linear",
                                    "ticks": [{"value": 0, "pixel": 100},
                                              {"value": 10, "pixel": 900}]},
          "y": {"axis": "y", "label": "y", "type": "log",
                "ticks": {"1": 400, "10": 250, "100": 100}},
          "series": [{"label": "s1", "colour": "tab:blue", "chart_type": "line"}]}
    s2 = metaspec.parse_meta(m2)
    check("E2: tick pixel pairs preserved",
          s2["x"]["ticks"] == [0.0, 10.0] and s2["x"]["tick_pixels"] == [100.0, 900.0],
          (s2["x"]["ticks"], s2["x"]["tick_pixels"]))
    check("E2: dict ticks value->pixel",
          s2["y"]["ticks"] == [1.0, 10.0, 100.0] and s2["y"]["tick_pixels"] == [400.0, 250.0, 100.0],
          (s2["y"]["ticks"], s2["y"]["tick_pixels"]))
    check("E2: label/colour/chart_type aliases",
          s2["series"][0]["name"] == "s1" and s2["series"][0]["color"] == (31, 119, 180)
          and s2["series"][0]["type"] == "line", s2["series"][0])
    # unicode superscript tick labels, categorical, axes nested in "axes"
    m3 = {"case_id": "uni", "axes": [{"name": "y", "scale": "log",
                                      "ticks": ["10⁰", "10¹", "10²", "10⁻¹"]},
                                     {"name": "x", "scale": "category",
                                      "ticks": ["A", "B", "C"]}],
          "series": [{"name": "s", "color": [200, 30, 30], "type": "bar"}],
          "categories": ["A", "B", "C"]}
    s3 = metaspec.parse_meta(m3)
    check("E3: unicode superscript ticks parsed",
          s3["y"]["ticks"] == [1.0, 10.0, 100.0, 0.1], s3["y"]["ticks"])
    check("E3: categorical x", s3["x"]["scale"] == "category" and s3["categories"] == ["A", "B", "C"],
          (s3["x"]["scale"], s3["categories"]))
    check("E3: rgb list colour + bar series",
          s3["series"][0]["color"] == (200, 30, 30) and s3["series"][0]["type"] == "bar",
          s3["series"][0])
    # overrides
    s4 = metaspec.apply_overrides(s1, {"x": {"range": [0, 20], "ticks": [0, 10, 20]},
                                       "series": [{"name": "Ctrl2", "color": "#ff0000"}]})
    check("E4: overrides replace range/ticks/series",
          s4["x"]["range"] == [0, 20] and s4["x"]["ticks"] == [0.0, 10.0, 20.0]
          and s4["series"][0]["name"] == "Ctrl2" and s4["series"][0]["color"] == (255, 0, 0),
          (s4["x"], s4["series"][0]["name"]))

    # ---------------- F. degraded path ---------------------------------------
    print("\n[F] degraded path (image missing / undecodable)")
    cd = work / "case_degraded"
    cd.mkdir(parents=True, exist_ok=True)
    meta_path = cd / "meta.json"
    meta_path.write_text(json.dumps({
        "case_id": "selfcheck-degraded", "x_axis": {"label": "x", "range": [0, 10]},
        "y_axis": {"label": "y", "range": [0, 5]},
        "series": [{"name": "A", "color": "#1f77b4", "type": "line"}]}), encoding="utf-8")
    out_f = cd / "output"; wk_f = cd / "work"
    run_pipeline(cd / "missing.png", meta_path, out_f, wk_f)
    check("F: result.json still written", (out_f / "result.json").exists())
    res_f = json.loads((out_f / "result.json").read_text(encoding="utf-8"))
    check("F: status degraded", res_f.get("status") == "degraded", res_f.get("status"))
    check("F: case_id preserved", res_f.get("case_id") == "selfcheck-degraded", res_f.get("case_id"))
    hdr, rws = _read_csv(out_f / "data.csv")
    check("F: data.csv header only", hdr == ["series", "x", "y"] and len(rws) == 0, len(rws))
    svg_f = svg_stats(out_f / "figure.svg")
    check("F: metadata-only SVG has axes text and no raster",
          svg_f["n_text"] >= 4 and svg_f["n_image"] == 0, svg_f["n_text"])
    # undecodable image bytes
    bad = cd / "bad.png"
    bad.write_bytes(b"not an image at all")
    out_f2 = cd / "output2"
    run_pipeline(bad, meta_path, out_f2, cd / "work2")
    res_f2 = json.loads((out_f2 / "result.json").read_text(encoding="utf-8"))
    check("F: undecodable image -> degraded with error", res_f2.get("status") == "degraded"
          and any("decode" in e for e in (res_f2.get("errors") or [])), res_f2.get("errors"))

    # ---------------- G. overrides fix a wrong meta ---------------------------
    print("\n[G] overrides (legend_bbox, tick_pixels, exclude_boxes)")
    cd = work / "case_line2"
    info = build_line_case(cd, case_id="selfcheck-line-override")
    # remove tick values from meta so calibration falls back to range;
    # then give explicit pixel tick pairs via overrides and force legend_bbox
    in_dir = info["input"]
    meta = json.loads((in_dir / "meta.json").read_text(encoding="utf-8"))
    meta["x_axis"] = {"label": "time (s)", "scale": "linear", "ticks": [0, 2, 4, 6, 8, 10],
                      "range": [0, 10]}
    meta["y_axis"] = {"label": "signal", "scale": "linear", "ticks": [0, 20, 40, 60, 80, 100],
                      "range": [0, 100]}
    meta["series"][0]["color"] = "#0000ff"   # wrong name-ish colour
    (in_dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    out_g = cd / "output"; wk_g = cd / "work"
    wk_g.mkdir(parents=True, exist_ok=True)
    frame = info["frame"]
    (wk_g / "digitize_overrides.json").write_text(json.dumps({
        "x": {"tick_values": [0, 2, 4, 6, 8, 10],
              "tick_pixels": [frame["x0"] + v / 10.0 * (frame["x1"] - frame["x0"])
                              for v in range(0, 11, 2)]},
        "y": {"tick_values": [0, 20, 40, 60, 80, 100],
              "tick_pixels": [frame["y1"] - v / 100.0 * (frame["y1"] - frame["y0"])
                              for v in range(0, 101, 20)]},
        "legend_bbox": [690, 80, 800, 140],
    }), encoding="utf-8")
    run_pipeline(in_dir / "figure.png", in_dir / "meta.json", out_g, wk_g)
    res, rep, svg = check_common("G", out_g, wk_g, "selfcheck-line-override")
    hdr, rows = _read_csv(out_g / "data.csv")
    rs = _num_rows_by_series(rows)
    for name, fn in info["truth"].items():
        pts = rs.get(name, [])
        errs = [abs(y - fn(x)) for x, y in pts]
        mx = max(errs) if errs else 1e9
        check("G: %s y within 1.6 of truth (override calibration)" % name,
              len(pts) >= 30 and mx <= 1.6, "n=%d maxerr=%.3f" % (len(pts), mx))
    check("G: calibration came from meta/override tick pairs",
          (rep.get("calibration") or {}).get("x", {}).get("method") == "meta_tick_pairs",
          (rep.get("calibration") or {}).get("x", {}).get("method"))
    s0 = (rep.get("series") or [{}])[0]
    check("G: colour 'blue' matched to observed pixel colour, drawn as meta hex",
          s0.get("match_color") == "#1f77b4" and s0.get("color") == "#0000ff",
          (s0.get("color"), s0.get("match_color")))


    # ---------------- I. despined, inward ticks, grid, black + dashed --------
    print("\n[I] despined axes, inward ticks, grid lines, black solid + orange dashed")
    cd = work / "case_despine"
    info = build_despine_case(cd)
    out_i = cd / "output"; wk_i = cd / "work"
    run_pipeline(info["input"] / "figure.png", info["input"] / "meta.json", out_i, wk_i)
    res, rep, svg = check_common("I", out_i, wk_i, "selfcheck-despine")
    header, rows = _read_csv(out_i / "data.csv")
    rs = _num_rows_by_series(rows)
    for name, fn in info["truth"].items():
        pts = rs.get(name, [])
        errs = [abs(y - fn(x)) for x, y in pts]
        mx = max(errs) if errs else 1e9
        min_n = 300 if name == "K" else 60
        check("I: %s y within 2.5 of truth" % name, len(pts) >= min_n and mx <= 2.5,
              "n=%d maxerr=%.3f" % (len(pts), mx))
        check("I: %s x spans [0,10]" % name, pts and min(p[0] for p in pts) < 0.15
              and max(p[0] for p in pts) > 9.45)
    check("I: calibration from inward ticks",
          (rep.get("calibration") or {}).get("x", {}).get("method") == "detected_ticks"
          and (rep.get("calibration") or {}).get("y", {}).get("method") == "detected_ticks",
          (rep.get("calibration") or {}).get("x", {}).get("method"))
    check("I: grid lines detected and excluded",
          len((rep.get("grid_lines") or {}).get("rows", [])) >= 3,
          (rep.get("grid_lines") or {}).get("rows", [])[:8])
    check("I: legend swatches excluded", len(rep.get("legend_boxes") or []) >= 1,
          rep.get("legend_boxes"))

    # ---------------- J. scatter ---------------------------------------------
    print("\n[J] scatter chart (markers only)")
    cd = work / "case_scatter"
    info = build_scatter_case(cd)
    out_j = cd / "output"; wk_j = cd / "work"
    run_pipeline(info["input"] / "figure.png", info["input"] / "meta.json", out_j, wk_j)
    res, rep, svg = check_common("J", out_j, wk_j, "selfcheck-scatter")
    header, rows = _read_csv(out_j / "data.csv")
    rs = _num_rows_by_series(rows)
    pts = rs.get("S", [])
    truth = info["truth"]
    check("J: 13 scatter markers recovered", len(pts) == 13, len(pts))
    if len(pts) == 13:
        xerr = max(abs(pts[i][0] - truth[i][0]) for i in range(13))
        yerr = max(abs(pts[i][1] - truth[i][1]) for i in range(13))
        check("J: scatter x within 0.08", xerr <= 0.08, "%.3f" % xerr)
        check("J: scatter y within 1.6", yerr <= 1.6, "%.3f" % yerr)
    series_part = svg["text"].split('id="legend"')[0]
    check("J: SVG series group contains 13 circles",
          series_part.count("<circle") == 13, series_part.count("<circle"))

    # ---------------- K. stacked bars -----------------------------------------
    print("\n[K] stacked vertical bars")
    cd = work / "case_stack"
    info = build_stack_case(cd)
    out_k = cd / "output"; wk_k = cd / "work"
    run_pipeline(info["input"] / "figure.png", info["input"] / "meta.json", out_k, wk_k)
    res, rep, svg = check_common("K", out_k, wk_k, "selfcheck-stack")
    header, rows = _read_csv(out_k / "data.csv")
    got = {}
    for s_, x_, y_ in rows:
        got.setdefault(s_, {})[x_] = float(y_)
    vals = info["truth"]["values"]
    cats = info["truth"]["categories"]
    for s_ in vals:
        ok = True
        det = []
        for ci, c in enumerate(cats):
            v = got.get(s_, {}).get(c)
            if v is None or abs(v - vals[s_][ci]) > 0.25:
                ok = False
            det.append("%s:%s" % (c, None if v is None else round(v, 2)))
        check("K: %s stacked segment heights within 0.25" % s_, ok, " ".join(det))
    check("K: SVG has 6 data bars", svg["text"].count('class="data-bar"') == 6,
          svg["text"].count('class="data-bar"'))
    check("K: warning mentions stacked layout",
          any("stacked" in w for w in (rep.get("warnings") or [])),
          [w for w in (rep.get("warnings") or []) if "stacked" in w])

    # ---------------- L. no tick marks, gray background, range calibration ----
    print("\n[L] no tick marks, grey background, meta range calibration")
    cd = work / "case_noticks"
    info = build_noticks_case(cd)
    out_l = cd / "output"; wk_l = cd / "work"
    run_pipeline(info["input"] / "figure.png", info["input"] / "meta.json", out_l, wk_l)
    res, rep, svg = check_common("L", out_l, wk_l, "selfcheck-noticks")
    header, rows = _read_csv(out_l / "data.csv")
    rs = _num_rows_by_series(rows)
    pts = rs.get("G", [])
    errs = [abs(y - info["truth"](x)) for x, y in pts]
    mx = max(errs) if errs else 1e9
    check("L: y within 1.2 of truth", len(pts) >= 100 and mx <= 1.2,
          "n=%d maxerr=%.3f" % (len(pts), mx))
    check("L: calibration falls back to meta range",
          (rep.get("calibration") or {}).get("x", {}).get("method") == "meta_range"
          and (rep.get("calibration") or {}).get("y", {}).get("method") == "meta_range",
          ((rep.get("calibration") or {}).get("x", {}).get("method"),
           (rep.get("calibration") or {}).get("y", {}).get("method")))
    check("L: grey background estimated", rep.get("background") != "#ffffff", rep.get("background"))


    # ---------------- M. transparent RGBA PNG (matplotlib-style) --------------
    print("\n[M] transparent RGBA PNG (alpha=0 background)")
    cd = work / "case_rgba"
    info = build_line_case(cd, case_id="selfcheck-rgba")
    # rebuild the same chart as an RGBA PNG with transparent background
    src_png = info["input"] / "figure.png"
    r_rgb = imgio.load_image(str(src_png))
    rgba_png = info["input"] / "figure_rgba.png"
    synthchart.save_png_rgba(str(rgba_png), r_rgb)
    out_m = cd / "output"; wk_m = cd / "work"
    out_m.mkdir(parents=True, exist_ok=True)
    (cd / "work").mkdir(parents=True, exist_ok=True)
    run_pipeline(rgba_png, info["input"] / "meta.json", out_m, wk_m)
    res, rep, svg = check_common("M", out_m, wk_m, "selfcheck-rgba")
    hdr2, rows_rgba = _read_csv(out_m / "data.csv")
    hdr_orig, rows_orig = _read_csv(out_a / "data.csv")
    check("M: RGBA decode recovers the same series", set(s for s, _, _ in rows_rgba) == {"A", "B"},
          set(s for s, _, _ in rows_rgba))
    rs = _num_rows_by_series(rows_rgba)
    for name, fn in info["truth"].items():
        pts = rs.get(name, [])
        errs = [abs(y - fn(x)) for x, y in pts]
        mx = max(errs) if errs else 1e9
        check("M: %s y within 1.6 of truth through RGBA" % name,
              len(pts) >= 30 and mx <= 1.6, "n=%d maxerr=%.3f" % (len(pts), mx))
    check("M: background estimated as white", rep.get("background") == "#ffffff",
          rep.get("background"))

    # ---------------- H. whitelist of produced extensions ---------------------
    print("\n[H] delivered file extensions")
    for out in (out_a, out_b, out_c, out_d, out_f, out_g):
        exts = {p.suffix.lower() for p in Path(out).iterdir() if p.is_file()}
        check("H: %s only text outputs" % Path(out).parent.name,
              exts <= {".csv", ".svg", ".json"}, sorted(exts))

    # ---------------- summary -------------------------------------------------
    failed = [c for c in CHECKS if not c["ok"]]
    print("\n================ SELFCHECK %s: %d/%d checks passed ================"
          % ("PASS" if not failed else "FAIL", len(CHECKS) - len(failed), len(CHECKS)))
    summary = {"passed": len(CHECKS) - len(failed), "total": len(CHECKS),
               "failed": failed, "checks": CHECKS}
    (work / "selfcheck_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    if not a.keep:
        pass  # keep outputs for inspection; they live under the work dir
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
