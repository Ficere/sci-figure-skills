#!/usr/bin/env python3
"""digitlib.py - core of the curve-image digitizer.

Pipeline (all pure standard library; optional Pillow only accelerates JPEG):

    meta.json --metaspec--> spec
    image     --imgio-----> Raster (RGB)
    1. detect plot frame (dark spines) + background + grid lines
    2. detect tick marks on the axes (outward or inward)
    3. calibrate pixel -> value for x (linear / category) and y (linear / log /
       height_fraction), using meta tick pairs > detected ticks > meta range >
       frame fallback
    4. match pixels to series colours (blend-aware), label components, drop
       legend swatches / annotation blobs
    5. extract per series: line curves (per-column), scatter points, bars
    6. write data.csv (series,x,y), editable figure.svg, digitize_report.json
       and result.json; diagnostics go to the work directory

Every entry point is fault tolerant: if the image or meta cannot be read the
function still writes result.json (status "degraded") and explains why.
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import sys
import time
from itertools import combinations
from pathlib import Path

_THIS = Path(__file__).resolve().parent
if str(_THIS) not in sys.path:
    sys.path.insert(0, str(_THIS))

import imgio          # noqa: E402
import metaspec       # noqa: E402
import svgplot        # noqa: E402

SKILL_NAME = "curve-image-digitizer"
SKILL_VERSION = "1.0"

DEFAULT_OPTIONS = {
    "max_points": 800,
    "alpha_min": 0.35,
    "perp_tol": 40.0,
    "min_ink": 30.0,
    "max_work_pixels": 3000000,
    "rdp_tol": 0.6,
    "diagnostics": True,
}


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def _load_json(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return None


def _write_json(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1, sort_keys=False, default=str)
        fh.write("\n")


def _fmt_num(v):
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if not math.isfinite(f):
        return ""
    if f == int(f) and abs(f) < 1e9:
        return str(int(f))
    return "%.6g" % f


def _median(vals):
    s = sorted(vals)
    n = len(s)
    if n == 0:
        return None
    if n % 2:
        return s[n // 2]
    return 0.5 * (s[n // 2 - 1] + s[n // 2])


def _sup(n):
    table = {"-": "⁻", "+": "", "0": "⁰", "1": "¹", "2": "²", "3": "³",
             "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹"}
    return "".join(table.get(ch, ch) for ch in str(n))


def fmt_tick(v, scale):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if scale == "log" and f > 0:
        z = math.log10(f)
        if abs(z - round(z)) < 1e-9:
            return "10" + _sup(int(round(z)))
    if f == 0:
        return "0"
    a = abs(f)
    if a >= 1e5 or a < 1e-3:
        s = "%.3g" % f
        m = re.match(r"([-+]?\d+(?:\.\d+)?)e([-+]?\d+)", s)
        if m:
            mant = m.group(1)
            ex = int(m.group(2))
            base = "10" + _sup(ex)
            return base if mant in ("1", "1.0") else mant + "×" + base
    return "%.6g" % f


# ---------------------------------------------------------------------------
# geometry: dark mask, lines, frame
# ---------------------------------------------------------------------------

def detect_dark(r, lum_max=95, chroma_max=60):
    w, h = r.width, r.height
    rgb = r.rgb
    m = bytearray(w * h)
    for y in range(h):
        base = y * w * 3
        row = y * w
        for x in range(w):
            i = base + 3 * x
            rr = rgb[i]
            gg = rgb[i + 1]
            bb = rgb[i + 2]
            mx = rr if rr > gg else gg
            if bb > mx:
                mx = bb
            mn = rr if rr < gg else gg
            if bb < mn:
                mn = bb
            if ((299 * rr + 587 * gg + 114 * bb) // 1000) < lum_max and (mx - mn) < chroma_max:
                m[row + x] = 1
    return m


def _runs(row, gap=1):
    """Runs of 1s, bridging gaps of up to ``gap`` zeros (gap=0: strict)."""
    w = len(row)
    runs = []
    pos = 0
    find = row.find
    while True:
        s = find(1, pos)
        if s < 0:
            break
        e = s
        while True:
            nxt = -1
            for k in range(1, gap + 2):
                j = e + k
                if j >= w:
                    break
                if row[j] == 1:
                    nxt = j
                    break
            if nxt < 0:
                break
            e = nxt
        runs.append((s, e))
        pos = e + 1
    return runs


def find_lines(mask, w, h, axis, min_len, gap=1):
    """Find long straight runs of 1s; merge runs across adjacent lines."""
    lines = []
    open_lines = []
    n = h if axis == "h" else w
    for idx in range(n):
        if axis == "h":
            seq = mask[idx * w:(idx + 1) * w]
        else:
            seq = mask[idx::w]
        runs = _runs(seq, gap)
        new_open = []
        for (s, e) in runs:
            if e - s + 1 < min_len:
                continue
            matched = None
            for ln in open_lines:
                if ln["last"] != idx - 1:
                    continue
                ov = min(e, ln["e"]) - max(s, ln["s"]) + 1
                if ov > 0.6 * min(e - s + 1, ln["e"] - ln["s"] + 1):
                    matched = ln
                    break
            if matched is not None:
                matched["last"] = idx
                matched["end"] = idx
                matched["s"] = min(matched["s"], s)
                matched["e"] = max(matched["e"], e)
                new_open.append(matched)
            else:
                ln = {"start": idx, "end": idx, "last": idx, "s": s, "e": e}
                lines.append(ln)
                new_open.append(ln)
        open_lines = new_open
    out = []
    for ln in lines:
        out.append({
            "pos": 0.5 * (ln["start"] + ln["end"]),
            "start": ln["s"],
            "end": ln["e"],
            "length": ln["e"] - ln["s"] + 1,
            "thickness": ln["end"] - ln["start"] + 1,
        })
    # merge collinear segments separated by a small gap (e.g. a curve crossing
    # the spine breaks the dark run on that row/column)
    out.sort(key=lambda l: (l["pos"], l["start"]))
    merged = []
    for ln in out:
        if merged:
            pm = merged[-1]
            if abs(pm["pos"] - ln["pos"]) <= max(2.5, pm["thickness"] + 1.0):
                gap = ln["start"] - pm["end"]
                max_gap = max(6, int(0.03 * max(pm["length"], ln["length"])))
                if 0 <= gap <= max_gap:
                    pm["start"] = min(pm["start"], ln["start"])
                    pm["end"] = max(pm["end"], ln["end"])
                    pm["length"] = pm["end"] - pm["start"] + 1
                    pm["pos"] = 0.5 * (pm["pos"] + ln["pos"])
                    pm["thickness"] = max(pm["thickness"], ln["thickness"])
                    continue
        merged.append(ln)
    return merged


def _h_to_line(ln):
    return {"y": ln["pos"], "x": ln["pos"], "start": ln["start"], "end": ln["end"],
            "length": ln["length"], "thickness": ln["thickness"]}


def select_frame(H, V, w, h):
    H2 = [l for l in H if l["length"] >= max(0.15 * w, 30)]
    V2 = [l for l in V if l["length"] >= max(0.15 * h, 30)]
    if not H2 and not V2:
        return None
    info = {"source": "auto", "bottom_spine": False, "top_spine": False,
            "left_spine": False, "right_spine": False}
    x0h = x1h = y0h = y1h = None
    x0v = x1v = y0v = y1v = None
    if H2:
        maxlen = max(l["length"] for l in H2)
        Hc = [l for l in H2 if l["length"] >= 0.55 * maxlen]
        bottom = max(Hc, key=lambda l: (l["y"], l["length"]))
        top = min(Hc, key=lambda l: (l["y"], -l["length"]))
        x0h, x1h = bottom["start"], bottom["end"]
        y1h = bottom["y"]
        if top is not bottom and abs(top["start"] - bottom["start"]) <= 0.08 * (x1h - x0h) \
                and abs(top["end"] - bottom["end"]) <= 0.08 * (x1h - x0h):
            y0h = top["y"]
            info["top_spine"] = True
        info["bottom_spine"] = True
    if V2:
        maxlen = max(l["length"] for l in V2)
        Vc = [l for l in V2 if l["length"] >= 0.55 * maxlen]
        left = min(Vc, key=lambda l: (l["x"], l["length"]))
        right = max(Vc, key=lambda l: (l["x"], l["length"]))
        y0v, y1v = left["start"], left["end"]
        x0v = left["x"]
        info["left_spine"] = True
        if right is not left and abs(right["start"] - left["start"]) <= 0.08 * (y1v - y0v) \
                and abs(right["end"] - left["end"]) <= 0.08 * (y1v - y0v):
            x1v = right["x"]
            info["right_spine"] = True
    if H2 and V2:
        w_span = max(1.0, x1h - x0h)
        h_span = max(1.0, y1v - y0v)
        x0 = x0h
        if abs(x0v - x0h) <= 0.06 * w_span:
            x0 = 0.5 * (x0v + x0h)
        x1 = x1h
        if x1v is not None and abs(x1v - x1h) <= 0.06 * w_span:
            x1 = 0.5 * (x1v + x1h)
        y1 = y1h
        if abs(y1v - y1h) <= 0.06 * h_span:
            y1 = 0.5 * (y1v + y1h)
        y0 = y0v
        if y0h is not None and abs(y0h - y0v) <= 0.06 * h_span:
            y0 = 0.5 * (y0h + y0v)
    elif H2:
        x0, x1 = x0h, x1h
        y1 = y1h
        y0 = y0h if y0h is not None else max(1.0, y1 - 0.75 * (x1 - x0))
    else:
        y0, y1 = y0v, y1v
        x0 = x0v
        x1 = x1v if x1v is not None else min(w - 1.0, x0 + 1.35 * (y1 - y0))
    if x1 - x0 < 20 or y1 - y0 < 20:
        return None
    info.update({"x0": x0, "y0": y0, "x1": x1, "y1": y1})
    return info


def estimate_bg(r, frame):
    w, h = r.width, r.height
    x0 = max(0, int(frame["x0"]) + 3)
    x1 = min(w, int(frame["x1"]) - 2)
    y0 = max(0, int(frame["y0"]) + 3)
    y1 = min(h, int(frame["y1"]) - 2)
    rgb = r.rgb
    counts = {}
    step = 3
    for y in range(y0, y1, step):
        base = y * w * 3
        for x in range(x0, x1, step):
            i = base + 3 * x
            key = (rgb[i] >> 3, rgb[i + 1] >> 3, rgb[i + 2] >> 3)
            counts[key] = counts.get(key, 0) + 1
    if not counts:
        return (255, 255, 255)
    key = max(counts, key=counts.get)
    exact = {}
    for y in range(y0, y1, step):
        base = y * w * 3
        for x in range(x0, x1, step):
            i = base + 3 * x
            if (rgb[i] >> 3, rgb[i + 1] >> 3, rgb[i + 2] >> 3) == key:
                col = (rgb[i], rgb[i + 1], rgb[i + 2])
                exact[col] = exact.get(col, 0) + 1
    if exact:
        return max(exact, key=exact.get)
    return (key[0] << 3, key[1] << 3, key[2] << 3)


def detect_gridlines(r, frame, bg):
    """Rows/columns that are mostly achromatic non-background (grid lines)."""
    w, h = r.width, r.height
    rgb = r.rgb
    x0 = max(0, int(frame["x0"]) + 3)
    x1 = min(w, int(frame["x1"]) - 2)
    y0 = max(0, int(frame["y0"]) + 3)
    y1 = min(h, int(frame["y1"]) - 2)
    wd = max(1, x1 - x0)
    ht = max(1, y1 - y0)
    bg_lum = (299 * bg[0] + 587 * bg[1] + 114 * bg[2]) // 1000
    rows = set()
    cols = set()
    row_counts = {}
    col_counts = {}
    for y in range(y0, y1):
        base = y * w * 3
        cnt = 0
        for x in range(x0, x1):
            i = base + 3 * x
            rr = rgb[i]
            gg = rgb[i + 1]
            bb = rgb[i + 2]
            mx = max(rr, gg, bb)
            mn = min(rr, gg, bb)
            if mx - mn < 14:
                lum = (299 * rr + 587 * gg + 114 * bb) // 1000
                if 105 <= lum <= bg_lum - 18:
                    cnt += 1
        if cnt >= 0.42 * wd:
            rows.add(y)
            row_counts[y] = cnt
    for x in range(x0, x1):
        cnt = 0
        for y in range(y0, y1):
            i = (y * w + x) * 3
            rr = rgb[i]
            gg = rgb[i + 1]
            bb = rgb[i + 2]
            mx = max(rr, gg, bb)
            mn = min(rr, gg, bb)
            if mx - mn < 14:
                lum = (299 * rr + 587 * gg + 114 * bb) // 1000
                if 105 <= lum <= bg_lum - 18:
                    cnt += 1
        if cnt >= 0.42 * ht:
            cols.add(x)
            col_counts[x] = cnt
    # keep only thin groups: collapse adjacent rows/cols (grid line thickness)
    return rows, cols


# ---------------------------------------------------------------------------
# tick marks
# ---------------------------------------------------------------------------

def _ticks_1d(dark, w, h, axis, line_pos, lo, hi, direction, maxlen):
    out = []
    if axis == "x":
        yline = int(round(line_pos))
        xa = int(round(lo)) + 1
        xb = int(round(hi))
        for x in range(max(0, xa), min(w, xb)):
            start = None
            for k in range(1, maxlen + 3):
                yy = yline + k if direction == "out" else yline - k
                if yy < 0 or yy >= h:
                    break
                if dark[yy * w + x]:
                    start = k
                    break
                if k > 2:
                    break
            if start is None:
                continue
            run = 0
            k = start
            while k <= maxlen + 3:
                yy = yline + k if direction == "out" else yline - k
                if yy < 0 or yy >= h:
                    break
                if dark[yy * w + x]:
                    run += 1
                    k += 1
                else:
                    break
            if run >= 2:
                out.append((x, run))
    else:
        xline = int(round(line_pos))
        ya = int(round(lo)) + 1
        yb = int(round(hi))
        for y in range(max(0, ya), min(h, yb)):
            start = None
            for k in range(1, maxlen + 3):
                xx = xline - k if direction == "out" else xline + k
                if xx < 0 or xx >= w:
                    break
                if dark[y * w + xx]:
                    start = k
                    break
                if k > 2:
                    break
            if start is None:
                continue
            run = 0
            k = start
            while k <= maxlen + 3:
                xx = xline - k if direction == "out" else xline + k
                if xx < 0 or xx >= w:
                    break
                if dark[y * w + xx]:
                    run += 1
                    k += 1
                else:
                    break
            if run >= 2:
                out.append((y, run))
    return out


def _cluster_ticks(cands, max_gap=2):
    cands = sorted(cands)
    clusters = []
    cur = []
    for pos, run in cands:
        if cur and pos - cur[-1][0] > max_gap:
            clusters.append(cur)
            cur = []
        cur.append((pos, run))
    if cur:
        clusters.append(cur)
    out = []
    for cl in clusters:
        if len(cl) > 8:
            continue
        pos = sum(p for p, _ in cl) / float(len(cl))
        ln = max(r for _, r in cl)
        out.append({"pos": pos, "length": ln, "width": len(cl)})
    return out


def detect_ticks(r, frame, which, dark):
    w, h = r.width, r.height
    x0, y0, x1, y1 = frame["x0"], frame["y0"], frame["x1"], frame["y1"]
    if which == "x":
        maxlen = max(4, min(16, int(0.025 * (y1 - y0)) + 3))
        out = _ticks_1d(dark, w, h, "x", y1, x0, x1, "out", maxlen)
        if len(out) < 2:
            inn = _ticks_1d(dark, w, h, "x", y1, x0, x1, "in", maxlen)
            if len(inn) > len(out):
                out = inn
        return _cluster_ticks(out)
    maxlen = max(4, min(16, int(0.025 * (x1 - x0)) + 3))
    out = _ticks_1d(dark, w, h, "y", x0, y0, y1, "out", maxlen)
    if len(out) < 2:
        inn = _ticks_1d(dark, w, h, "y", x0, y0, y1, "in", maxlen)
        if len(inn) > len(out):
            out = inn
    return _cluster_ticks(out)


# ---------------------------------------------------------------------------
# calibration
# ---------------------------------------------------------------------------

def _transform(v, scale):
    if scale == "log":
        if v is None or v <= 0:
            return None
        return math.log10(v)
    return v


def _fit_line(pairs):
    n = len(pairs)
    if n < 2:
        return None
    xs = [p for p, _ in pairs]
    ys = [v for _, v in pairs]
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    a = sxy / sxx
    b = my - a * mx
    resid = max(abs(y - (a * x + b)) for x, y in pairs)
    return a, b, resid


def _fit_transformed(pairs_pv, scale):
    """pairs_pv: [(pixel, value)] ; returns (a, b, resid, pairs) or None."""
    tp = []
    for px, v in pairs_pv:
        tv = _transform(v, scale)
        if tv is None:
            return None
        tp.append((float(px), tv))
    fit = _fit_line(tp)
    if not fit:
        return None
    a, b, resid = fit
    return a, b, resid, pairs_pv


def _fit_from_detected(detected, values, which, scale, vrange=None, p_span=None):
    """Fit pixel->value using tick marks found in the image + tick values.

    Tolerates minor ticks, spurious marks (e.g. a curve crossing the axis) and
    missing marks.  Candidates are scored by: number of tick values matched,
    number of tick values whose predicted pixel lands on a detected mark, then
    consistency with the meta range (tie-break), then residual.
    """
    pos = sorted(d["pos"] for d in detected)
    k = len(values)
    if len(pos) < 2 or k < 2:
        return None

    def ordered(plist):
        return list(plist) if which == "x" else sorted(plist, reverse=True)

    p_min = p_span[0] if p_span else min(pos)
    p_max = p_span[1] if p_span else max(pos)

    def score_of(sel_pos, sel_vals, fit):
        a, b, resid = fit[0], fit[1], fit[2]
        if a == 0:
            return None
        if which == "x" and a <= 0:
            return None
        if which == "y" and a >= 0:
            return None
        px_err = resid / abs(a)
        inl = 0
        for v in values:
            tv = _transform(v, scale)
            if tv is None:
                continue
            pp = (tv - b) / a
            for q in pos:
                if abs(pp - q) <= 3.0:
                    inl += 1
                    break
        rp = 0.0
        if vrange and len(vrange) == 2:
            try:
                ref = sorted([float(vrange[0]), float(vrange[1])])
                v_lo = _value_from(scale, a, b, p_min)
                v_hi = _value_from(scale, a, b, p_max)
                if v_lo is not None and v_hi is not None:
                    pred = sorted([v_lo, v_hi])
                    span = max(abs(ref[1] - ref[0]), 1e-12)
                    rp = (abs(pred[0] - ref[0]) + abs(pred[1] - ref[1])) / span
            except (TypeError, ValueError):
                rp = 0.0
        return (len(sel_vals), inl, -rp, -round(px_err, 4))

    best = None

    def consider(sel_pos, sel_vals):
        nonlocal best
        if len(sel_pos) != len(sel_vals) or len(sel_pos) < 2:
            return
        fit = _fit_transformed(list(zip(ordered(sel_pos), sel_vals)), scale)
        if not fit:
            return
        if fit[2] / abs(fit[0]) > 2.0 if fit[0] else True:
            return
        sc = score_of(sel_pos, sel_vals, fit)
        if sc is None:
            return
        if best is None or sc > best[0]:
            best = (sc, fit)

    lens = sorted(d.get("length", 1) for d in detected)
    med = lens[len(lens) // 2]
    longpos = sorted(d["pos"] for d in detected if d.get("length", 1) >= med)
    pool = longpos if len(longpos) >= k else pos
    try:
        import math as _math
        combos = _math.comb(len(pool), k) if len(pool) >= k else 0
    except Exception:
        combos = 10 ** 9
    if len(pool) >= k and combos <= 60000:
        for c in combinations(pool, k):
            consider(c, values)
    # fewer marks: drop up to two outliers / match consecutive value runs
    if len(pool) <= 14 and k <= 14:
        max_m = min(len(pool), k, k - 1)
        min_m = max(2, max_m - 2)
        for m in range(max_m, min_m - 1, -1):
            for psel in combinations(pool, m):
                for i in range(0, k - m + 1):
                    consider(psel, values[i:i + m])
    if best is None and len(pool) < k:
        for i in range(0, k - len(pool) + 1):
            consider(pool, values[i:i + len(pool)])
    if best is not None:
        return best[1]
    if len(pos) > k and k >= 2:
        idxs = [int(round(i * (len(pos) - 1) / float(k - 1))) for i in range(k)]
        sel = [pos[i] for i in idxs]
        fit = _fit_transformed(list(zip(ordered(sel), values)), scale)
        if fit:
            sc = score_of(sel, values, fit)
            if sc is not None:
                return fit
    return None


def _value_from(scale, a, b, p):
    z = a * p + b
    if scale == "log":
        try:
            return 10.0 ** z
        except OverflowError:
            return None
    return z


def pixel_of(cal, value):
    if cal is None or value is None:
        return None
    scale = cal.get("scale")
    if scale == "category":
        return None
    a = cal.get("a")
    b = cal.get("b")
    if a is None or b is None or a == 0:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    if scale == "log":
        if v <= 0:
            return None
        return (math.log10(v) - b) / a
    return (v - b) / a


def value_at(cal, pixel):
    if cal is None:
        return None
    if cal.get("scale") == "category":
        return None
    a = cal.get("a")
    b = cal.get("b")
    if a is None or b is None:
        return None
    return _value_from(cal.get("scale"), a, b, pixel)


def calibrate_axis(axis, detected, frame, which, warnings):
    scale = axis.get("scale") or "linear"
    x0, y0, x1, y1 = frame["x0"], frame["y0"], frame["x1"], frame["y1"]
    if which == "x":
        p_min, p_max = x0, x1
    else:
        p_min, p_max = y1, y0
    span = axis.get("pixel_span")
    if span and len(span) == 2 and all(isinstance(s, (int, float)) for s in span):
        s0, s1 = min(span), max(span)
        if which == "x":
            p_min, p_max = s0, s1
        else:
            p_min, p_max = s1, s0
    cal = {"scale": scale, "a": None, "b": None, "method": None, "residual": None,
           "tick_pairs": [], "detected_ticks": [d["pos"] for d in (detected or [])],
           "pixel_span": [p_min, p_max], "warnings": []}
    if scale == "category":
        cal.update({"a": 1.0, "b": 0.0, "method": "category_positions"})
        cal["frame_values"] = [0, max(0, len(axis.get("categories") or []) - 1)]
        return cal
    vals = [v for v in (axis.get("ticks") or []) if v is not None]
    tpix = axis.get("tick_pixels") or []
    pairs_meta = []
    if vals and tpix and len(vals) == len(tpix):
        for v, px in zip(vals, tpix):
            if px is not None and v is not None:
                pairs_meta.append((float(px), float(v)))

    def finish(a, b, method, pairs, resid):
        cal.update({"a": a, "b": b, "method": method, "tick_pairs": pairs,
                    "residual": resid})
        cal["frame_values"] = [_value_from(scale, a, b, p_min),
                               _value_from(scale, a, b, p_max)]
        return cal

    # 1. explicit (pixel, value) tick pairs from meta
    if len(pairs_meta) >= 2:
        fit = _fit_transformed(pairs_meta, scale)
        if fit:
            a, b, resid, _pairs = fit
            if which == "x" and a <= 0:
                warnings.append("meta x tick pairs imply a non-positive slope "
                                "(values decrease to the right)")
            if which == "y" and a >= 0:
                warnings.append("meta y tick pairs imply values rise downward")
            return finish(a, b, "meta_tick_pairs", pairs_meta, resid)

    # 2. tick marks detected in the image + tick values from meta
    if detected and len(vals) >= 2 and scale != "category":
        fit = _fit_from_detected(detected, vals, which, scale,
                                 vrange=axis.get("range"), p_span=(p_min, p_max))
        if fit:
            a, b, resid, pairs = fit
            ok = True
            if a == 0:
                ok = False
            elif which == "x" and a <= 0:
                ok = False
            elif which == "y" and a >= 0:
                ok = False
            if ok:
                # residual tolerance: ~1.8 px in the transformed space
                px_err = resid / abs(a) if a else 1e9
                tv = [_transform(v, scale) for v in vals]
                tv = [t for t in tv if t is not None]
                tspan = (max(tv) - min(tv)) if tv else 0
                rel = resid / tspan if tspan else 0
                if px_err <= 1.8 and rel <= 0.03:
                    return finish(a, b, "detected_ticks", pairs, resid)
                warnings.append("%s: detected ticks did not fit the tick values "
                                "(residual %.2f px); ignored" % (which, px_err))

    # 3. axis range mapped onto the plot frame
    vrange = axis.get("range")
    if vrange and len(vrange) == 2 and scale != "category":
        try:
            vmin, vmax = sorted([float(vrange[0]), float(vrange[1])])
        except (TypeError, ValueError):
            vmin = vmax = None
        if vmin is not None and (p_max - p_min) != 0:
            if scale == "log":
                if vmin > 0 and vmax > 0:
                    zmin, zmax = math.log10(vmin), math.log10(vmax)
                    a = (zmax - zmin) / (p_max - p_min)
                    b = zmin - a * p_min
                    return finish(a, b, "meta_range", [], None)
            else:
                a = (vmax - vmin) / (p_max - p_min)
                b = vmin - a * p_min
                return finish(a, b, "meta_range", [], None)

    # 4. height-fraction axis: 0 at the bottom of the frame, 1 at the top
    if scale == "height_fraction":
        vmin, vmax = (0.0, 1.0)
        if axis.get("invert"):
            vmin, vmax = 1.0, 0.0
        a = (vmax - vmin) / (p_max - p_min)
        b = vmin - a * p_min
        return finish(a, b, "height_fraction_frame", [], None)

    # 5. tick values only: assume the outer ticks sit on the frame edges
    if len(vals) >= 2 and scale != "category":
        tv = [_transform(v, scale) for v in vals]
        if all(t is not None for t in tv):
            tmin, tmax = min(tv), max(tv)
            if tmax > tmin:
                a = (tmax - tmin) / (p_max - p_min)
                b = tmin - a * p_min
                warnings.append("%s: only tick values were given; assumed the outer "
                                "ticks sit at the frame edges (may be off by the "
                                "axis padding) - check the diagnostic overlay and "
                                "provide tick_pixels / range in overrides if needed"
                                % which)
                return finish(a, b, "ticks_span_frame", [], None)

    # 6. last resort: normalised frame coordinates
    a = 1.0 / (p_max - p_min) if p_max != p_min else 1.0
    b = -a * p_min
    warnings.append("%s: no usable tick information; values are normalised "
                    "frame coordinates (0-1)" % which)
    return finish(a, b, "normalized_frame", [], None)


def category_positions(axis, detected, frame):
    labels = axis.get("categories") or [str(l) for l in (axis.get("tick_labels") or []) if l is not None]
    if not labels:
        labels = [str(t) for t in (axis.get("ticks") or []) if t is not None]
    tpix = axis.get("tick_pixels") or []
    pixels = []
    if tpix and len(tpix) >= len(labels) and all(isinstance(p, (int, float)) for p in tpix[:len(labels)]):
        pixels = [float(p) for p in tpix[:len(labels)]]
    elif detected and len(detected) >= len(labels):
        if len(detected) == len(labels):
            pixels = [d["pos"] for d in sorted(detected, key=lambda d: d["pos"])]
        else:
            ds = sorted(detected, key=lambda d: -d.get("length", 1))[:len(labels)]
            pixels = sorted(d["pos"] for d in ds)
    if (not pixels) and labels:
        n = len(labels)
        p_lo, p_hi = frame["x0"], frame["x1"]
        pixels = [p_lo + (i + 0.5) * (p_hi - p_lo) / n for i in range(n)]
    return labels, pixels


# ---------------------------------------------------------------------------
# connected components (run based, 8-connected)
# ---------------------------------------------------------------------------

def label_components(mask, w, h, x_lo=0, x_hi=None, y_lo=0, y_hi=None):
    if x_hi is None:
        x_hi = w
    labels = [0] * (w * h)
    parent = [0]
    next_label = 1
    runs_prev = []
    x_lo = max(0, int(x_lo))
    x_hi = min(w, int(x_hi))
    y_lo = max(0, int(y_lo))
    y_hi = min(h, int(y_hi))
    for y in range(y_lo, y_hi):
        rowbase = y * w
        seg = mask[rowbase + x_lo:rowbase + x_hi]
        runs = _runs(seg, 0)
        runs_cur = []
        for (s, e) in runs:
            s += x_lo
            e += x_lo
            lbl = 0
            for (ps, pe, pl) in runs_prev:
                if pe < s - 1:
                    continue
                if ps > e + 1:
                    break
                r = pl
                while parent[r] != r:
                    parent[r] = parent[parent[r]]
                    r = parent[r]
                if lbl == 0:
                    lbl = r
                elif r != lbl:
                    ra = lbl
                    while parent[ra] != ra:
                        parent[ra] = parent[parent[ra]]
                        ra = parent[ra]
                    if ra < r:
                        parent[r] = ra
                        lbl = ra
                    else:
                        parent[ra] = r
                        lbl = r
            if lbl == 0:
                lbl = next_label
                parent.append(lbl)
                next_label += 1
            runs_cur.append((s, e, lbl))
            base = rowbase + s
            for i in range(s, e + 1):
                labels[base + i - s] = lbl
        runs_prev = runs_cur
    # compress labels to roots
    remap = {}

    def root(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    comps = {}
    for y in range(y_lo, y_hi):
        rowbase = y * w
        for x in range(x_lo, x_hi):
            l = labels[rowbase + x]
            if l:
                r = remap.get(l)
                if r is None:
                    r = root(l)
                    remap[l] = r
                    labels[rowbase + x] = r
                elif r != l:
                    labels[rowbase + x] = r
                c = comps.get(r)
                if c is None:
                    comps[r] = {"id": r, "x0": x, "x1": x, "y0": y, "y1": y, "size": 1}
                else:
                    c["size"] += 1
                    if x < c["x0"]:
                        c["x0"] = x
                    elif x > c["x1"]:
                        c["x1"] = x
                    if y < c["y0"]:
                        c["y0"] = y
                    elif y > c["y1"]:
                        c["y1"] = y
    out = []
    for c in comps.values():
        c["w"] = c["x1"] - c["x0"] + 1
        c["h"] = c["y1"] - c["y0"] + 1
        c["cx"] = 0.5 * (c["x0"] + c["x1"])
        c["cy"] = 0.5 * (c["y0"] + c["y1"])
        out.append(c)
    return labels, out


# ---------------------------------------------------------------------------
# colours: palette peaks, colour resolution, pixel matching
# ---------------------------------------------------------------------------

def _cdist(a, b):
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def infer_palette(r, frame, bg, limit=10):
    """Find dominant non-background colours inside the plot frame."""
    w, h = r.width, r.height
    rgb = r.rgb
    x0 = max(0, int(frame["x0"]) + 2)
    x1 = min(w, int(frame["x1"]) - 1)
    y0 = max(0, int(frame["y0"]) + 2)
    y1 = min(h, int(frame["y1"]) - 1)
    bins = {}
    step = 1
    for y in range(y0, y1, step):
        base = y * w * 3
        for x in range(x0, x1, step):
            i = base + 3 * x
            rr = rgb[i]
            gg = rgb[i + 1]
            bb = rgb[i + 2]
            d2 = (rr - bg[0]) ** 2 + (gg - bg[1]) ** 2 + (bb - bg[2]) ** 2
            if d2 < 1600:
                continue
            mx = max(rr, gg, bb)
            mn = min(rr, gg, bb)
            chroma = mx - mn
            lum = (299 * rr + 587 * gg + 114 * bb) // 1000
            if chroma < 20 and lum > 110:
                continue
            key = (rr >> 4, gg >> 4, bb >> 4)
            b = bins.get(key)
            if b is None:
                bins[key] = [rr, gg, bb, 1]
            else:
                b[0] += rr
                b[1] += gg
                b[2] += bb
                b[3] += 1
    peaks = []
    for (kr, kg, kb), (sr, sg, sb, n) in bins.items():
        if n < 6:
            continue
        col = (sr // n, sg // n, sb // n)
        merged = False
        for pk in peaks:
            if _cdist(pk[0], col) < 45 and n < pk[1] * 2:
                # merge into the bigger peak (weighted average)
                w0 = pk[1]
                pk[0] = ((pk[0][0] * w0 + col[0] * n) // (w0 + n),
                         (pk[0][1] * w0 + col[1] * n) // (w0 + n),
                         (pk[0][2] * w0 + col[2] * n) // (w0 + n))
                pk[1] += n
                merged = True
                break
        if not merged:
            peaks.append([col, n])
    peaks.sort(key=lambda p: -p[1])
    return [(p[0], p[1]) for p in peaks[:limit]]


def resolve_series_colors(spec, peaks, warnings):
    series = spec["series"]
    n = len(series)
    used = set()
    out = [None] * n
    for i, s in enumerate(series):
        c = s.get("color")
        if c is None:
            continue
        best = None
        bestd = 1e9
        for pi, (pcol, _cnt) in enumerate(peaks):
            if pi in used:
                continue
            d = _cdist(c, pcol)
            if d < bestd:
                bestd = d
                best = pi
        if best is not None and bestd <= 60:
            used.add(best)
            out[i] = peaks[best][0]
            if bestd > 12:
                warnings.append("series %r: meta colour %s refined to the observed "
                                "pixel colour %s" % (s.get("name"), imgio.rgb_to_hex(c),
                                                     imgio.rgb_to_hex(out[i])))
        else:
            # hue-direction fallback for named colours ("blue" vs tab:blue)
            def centred(x):
                m = (x[0] + x[1] + x[2]) / 3.0
                return (x[0] - m, x[1] - m, x[2] - m)
            cv = centred(c)
            cn = math.sqrt(sum(v * v for v in cv))
            adopted = None
            adopted_score = 0.0
            chroma_c = max(c) - min(c)
            if cn > 10:
                for pi, (pcol, _cnt) in enumerate(peaks):
                    if pi in used:
                        continue
                    pv = centred(pcol)
                    pn = math.sqrt(sum(v * v for v in pv))
                    if pn <= 10:
                        continue
                    cos = sum(a * b for a, b in zip(cv, pv)) / (cn * pn)
                    if cos < 0.85:
                        continue
                    chroma_p = max(pcol) - min(pcol)
                    sat = 0.2 + 0.8 * min(1.0, (chroma_p + 1.0) / max(1.0, chroma_c))
                    score = cos * sat
                    if score > adopted_score:
                        adopted_score = score
                        adopted = pi
            if adopted is not None:
                used.add(adopted)
                out[i] = peaks[adopted][0]
                warnings.append("series %r: meta colour %s mapped to the observed "
                                "colour %s by hue" % (s.get("name"), imgio.rgb_to_hex(c),
                                                      imgio.rgb_to_hex(out[i])))
            else:
                out[i] = c
    # series without a colour get the remaining peaks or the tab10 default
    for i, s in enumerate(series):
        if out[i] is not None:
            continue
        pick = None
        for pi, (pcol, _cnt) in enumerate(peaks):
            if pi not in used:
                pick = pi
                break
        if pick is not None:
            used.add(pick)
            out[i] = peaks[pick][0]
        else:
            out[i] = imgio.TAB10[i % len(imgio.TAB10)]
        warnings.append("series %r: no colour in meta; using %s"
                        % (s.get("name"), imgio.rgb_to_hex(out[i])))
    # final safety: ensure distinct colours per series where possible
    for i in range(n):
        for j in range(i + 1, n):
            if out[i] is not None and out[j] is not None and _cdist(out[i], out[j]) < 20:
                warnings.append("series %r and %r have nearly identical colours (%s); "
                                "separation may be imperfect" % (
                                    series[i].get("name"), series[j].get("name"),
                                    imgio.rgb_to_hex(out[i])))
    return out


def match_masks(r, frame, bg, colors, opts, grid_rows=None, grid_cols=None):
    w, h = r.width, r.height
    x0 = max(0, int(round(frame["x0"])) + 2)
    x1 = min(w, int(round(frame["x1"])) - 1)
    y0 = max(0, int(round(frame["y0"])) + 2)
    y1 = min(h, int(round(frame["y1"])) - 1)
    masks = [bytearray(w * h) for _ in colors]
    entries = []
    for c in colors:
        if c is None:
            entries.append(None)
            continue
        d = (c[0] - bg[0], c[1] - bg[1], c[2] - bg[2])
        d2 = d[0] * d[0] + d[1] * d[1] + d[2] * d[2]
        entries.append((d, d2) if d2 >= 400 else None)
    alpha_min = float(opts.get("alpha_min", 0.35))
    perp_tol = float(opts.get("perp_tol", 40.0))
    perp_tol2 = perp_tol * perp_tol
    min_ink2 = float(opts.get("min_ink", 30.0)) ** 2
    rgb = r.rgb
    grid_rows = grid_rows or set()
    grid_cols = grid_cols or set()
    for y in range(y0, y1):
        if y in grid_rows:
            continue
        base = y * w * 3
        rowbase = y * w
        for x in range(x0, x1):
            if x in grid_cols:
                continue
            i = base + 3 * x
            pr = rgb[i] - bg[0]
            pg = rgb[i + 1] - bg[1]
            pb = rgb[i + 2] - bg[2]
            v2 = pr * pr + pg * pg + pb * pb
            if v2 < min_ink2 or v2 > 220000:
                continue
            best = -1
            best_perp2 = perp_tol2 + 1.0
            best_alpha = 0.0
            for si, entry in enumerate(entries):
                if entry is None:
                    continue
                d, d2 = entry
                dotv = pr * d[0] + pg * d[1] + pb * d[2]
                alpha = dotv / d2
                if alpha < alpha_min or alpha > 3.0:
                    continue
                perp2 = v2 - alpha * alpha * d2
                if perp2 <= perp_tol2:
                    if best < 0 or perp2 < best_perp2 - 1.5 or \
                            (abs(perp2 - best_perp2) <= 1.5 and alpha > best_alpha):
                        best = si
                        best_perp2 = perp2 if perp2 > 0 else 0.0
                        best_alpha = alpha
            if best >= 0:
                masks[best][rowbase + x] = 1
    return masks


# ---------------------------------------------------------------------------
# legend detection
# ---------------------------------------------------------------------------

def _is_swatch(c, frame, allow_blob=False):
    pw = frame["x1"] - frame["x0"]
    ph = frame["y1"] - frame["y0"]
    if allow_blob and 6 <= c["size"] <= 400 and c["w"] <= 20 and c["h"] <= 20:
        aspect = c["w"] / float(max(1, c["h"]))
        if 0.4 <= aspect <= 2.5:
            return True
    if c["h"] > max(7, 0.015 * ph):
        return False
    if c["w"] < 8 or c["w"] > 0.25 * pw:
        return False
    if c["w"] < 2.2 * c["h"]:
        return False
    if c["size"] < 10:
        return False
    if c["size"] > 0.008 * pw * ph:
        return False
    return True


def _dark_bbox_region(r, dark, frame, xa, xb, ya, yb):
    w, h = r.width, r.height
    xa = max(0, int(xa))
    xb = min(w, int(xb))
    ya = max(0, int(ya))
    yb = min(h, int(yb))
    bx0 = by0 = 10 ** 9
    bx1 = by1 = -1
    cnt = 0
    for y in range(ya, yb):
        rowbase = y * w
        for x in range(xa, xb):
            if dark[rowbase + x]:
                cnt += 1
                if x < bx0:
                    bx0 = x
                if x > bx1:
                    bx1 = x
                if y < by0:
                    by0 = y
                if y > by1:
                    by1 = y
    if cnt < 8 or bx1 < 0:
        return None
    return [bx0, by0, bx1, by1]


def detect_legend_boxes(cands, frame, r, dark, meta_bbox=None):
    """cands: list of (series_index, comp).  Returns (boxes, location_hint)."""
    boxes = []
    if meta_bbox:
        boxes.append([int(round(v)) for v in meta_bbox])
    pw = frame["x1"] - frame["x0"]
    ph = frame["y1"] - frame["y0"]
    n = len(cands)
    if not n:
        return boxes, None
    parent = list(range(n))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(n):
        si, ci = cands[i]
        for j in range(i + 1, n):
            sj, cj = cands[j]
            if si == sj:
                continue
            ov = min(ci["x1"], cj["x1"]) - max(ci["x0"], cj["x0"]) + 1
            if ov < 0.5 * min(ci["w"], cj["w"]):
                continue
            dy = abs(ci["cy"] - cj["cy"])
            if 5 <= dy <= max(60.0, 0.12 * ph):
                union(i, j)
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    location = None
    for root, idxs in groups.items():
        sis = {cands[i][0] for i in idxs}
        comps = [cands[i][1] for i in idxs]
        if len(sis) >= 2:
            x0 = min(c["x0"] for c in comps)
            y0 = min(c["y0"] for c in comps)
            x1 = max(c["x1"] for c in comps)
            y1 = max(c["y1"] for c in comps)
            # extend to the legend text (dark pixels to the right)
            tb = _dark_bbox_region(r, dark, frame, x1 + 2, min(frame["x1"], x1 + 0.45 * pw),
                                   y0 - 12, y1 + 12)
            if tb:
                x1 = max(x1, tb[2])
                y0 = min(y0, tb[1])
                y1 = max(y1, tb[3])
            boxes.append([x0 - 3, y0 - 3, x1 + 3, y1 + 3])
            cy = 0.5 * (y0 + y1)
            cx = 0.5 * (x0 + x1)
            if location is None:
                v = "upper" if cy < frame["y0"] + 0.5 * ph else "lower"
                h = "right" if cx > frame["x0"] + 0.5 * pw else "left"
                location = "%s %s" % (v, h)
    # single-series or ungrouped corner swatches
    grouped = set()
    for root, idxs in groups.items():
        if len({cands[i][0] for i in idxs}) >= 2:
            grouped.update(idxs)
    for i in range(n):
        if i in grouped:
            continue
        si, c = cands[i]
        pw = frame["x1"] - frame["x0"]
        ph = frame["y1"] - frame["y0"]
        in_corner = (c["cy"] < frame["y0"] + 0.2 * ph or c["cy"] > frame["y1"] - 0.2 * ph) and \
                    (c["cx"] < frame["x0"] + 0.45 * pw or c["cx"] > frame["x1"] - 0.45 * pw)
        if not in_corner:
            continue
        tb = _dark_bbox_region(r, dark, frame, c["x1"] + 2, min(frame["x1"], c["x1"] + 0.35 * pw),
                               c["cy"] - 12, c["cy"] + 12)
        if tb and (tb[2] - tb[0]) >= 4:
            boxes.append([c["x0"] - 3, c["y0"] - 3, tb[2] + 3, max(c["y1"], tb[3]) + 3])
            if location is None:
                v = "upper" if c["cy"] < frame["y0"] + 0.5 * ph else "lower"
                h = "right" if c["cx"] > frame["x0"] + 0.5 * pw else "left"
                location = "%s %s" % (v, h)
    # clamp and dedupe
    out = []
    for b in boxes:
        b2 = [max(0, int(b[0])), max(0, int(b[1])),
              min(r.width - 1, int(b[2])), min(r.height - 1, int(b[3]))]
        if b2[2] > b2[0] and b2[3] > b2[1] and b2 not in out:
            out.append(b2)
    return out, location


def _clear_boxes(mask, w, h, boxes):
    for (x0, y0, x1, y1) in boxes:
        for y in range(max(0, int(y0)), min(h, int(y1) + 1)):
            rowbase = y * w
            for x in range(max(0, int(x0)), min(w, int(x1) + 1)):
                mask[rowbase + x] = 0


# ---------------------------------------------------------------------------
# series extraction
# ---------------------------------------------------------------------------

def _rdp_indices(pts, tol):
    n = len(pts)
    if n < 3:
        return list(range(n))
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        ax, ay = pts[a][2], pts[a][3]
        bx, by = pts[b][2], pts[b][3]
        dx = bx - ax
        dy = by - ay
        denom = dx * dx + dy * dy
        maxd = -1.0
        idx = -1
        for i in range(a + 1, b):
            px, py = pts[i][2], pts[i][3]
            if denom == 0:
                d = math.hypot(px - ax, py - ay)
            else:
                t = ((px - ax) * dx + (py - ay) * dy) / denom
                if t < 0:
                    t = 0.0
                elif t > 1:
                    t = 1.0
                d = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
            if d > maxd:
                maxd = d
                idx = i
        if maxd > tol and idx > 0:
            keep[idx] = True
            stack.append((a, idx))
            stack.append((idx, b))
    return [i for i in range(n) if keep[i]]


def _line_points(labels, comps, keep, frame, w, h, calx, caly, opts, warnings):
    x0 = max(0, int(round(frame["x0"])))
    x1 = min(w - 1, int(round(frame["x1"])))
    y0 = max(0, int(round(frame["y0"])))
    y1 = min(h - 1, int(round(frame["y1"])))
    cols = {}
    for y in range(y0, y1 + 1):
        rowbase = y * w
        for x in range(x0, x1 + 1):
            l = labels[rowbase + x]
            if l and l in keep:
                c = cols.get(x)
                if c is None:
                    cols[x] = [y]
                else:
                    c.append(y)
    pts = []
    for x in sorted(cols):
        ys = sorted(cols[x])
        clusters = []
        cur = [ys[0]]
        for yy in ys[1:]:
            if yy - cur[-1] <= 3:
                cur.append(yy)
            else:
                clusters.append(cur)
                cur = [yy]
        clusters.append(cur)
        best = clusters[0]
        for cl in clusters[1:]:
            if len(cl) > len(best):
                best = cl
        ymed = _median(best)
        xv = value_at(calx, x + 0.5)
        yv = value_at(caly, ymed)
        if xv is None or yv is None:
            continue
        pts.append((xv, yv, x + 0.5, ymed))
    max_pts = int(opts.get("max_points", 800))
    if len(pts) > max_pts and max_pts >= 2:
        step = (len(pts) - 1) / float(max_pts - 1)
        idx = sorted(set(min(len(pts) - 1, int(round(i * step))) for i in range(max_pts)))
        pts = [pts[i] for i in idx]
    return [(p[0], p[1]) for p in pts]


def _scatter_points(comps, frame, w, h, calx, caly, opts):
    pts = []
    for c in comps:
        if c["size"] < 3:
            continue
        xv = value_at(calx, c["cx"])
        yv = value_at(caly, c["cy"])
        if xv is None or yv is None:
            continue
        pts.append((xv, yv))
    pts.sort(key=lambda p: p[0])
    return pts


def extract_all(raster, spec, frame, calx, caly, opts, overrides_boxes, warnings):
    w, h = raster.width, raster.height
    bg = estimate_bg(raster, frame)
    dark = detect_dark(raster)
    grid_rows, grid_cols = detect_gridlines(raster, frame, bg)
    peaks = infer_palette(raster, frame, bg, 10)
    colors = resolve_series_colors(spec, peaks, warnings)
    masks = match_masks(raster, frame, bg, colors, opts, grid_rows, grid_cols)
    # safety net: a series whose colour matched no pixels -> retry with the
    # observed peak of most similar hue
    for si, srec in enumerate(spec["series"]):
        if masks[si] is not None and any(masks[si]):
            continue
        c = colors[si]
        if c is None or not peaks:
            continue
        best = None
        bestscore = 0.0
        bestcos = 0.0
        mc = sum(c) / 3.0
        cv = (c[0] - mc, c[1] - mc, c[2] - mc)
        cn = math.sqrt(sum(v * v for v in cv))
        chroma_c = max(c) - min(c)
        if cn <= 10:
            continue
        for pi, (pcol, _cnt) in enumerate(peaks):
            if _cdist(pcol, c) < 25:
                continue
            mp = sum(pcol) / 3.0
            pv = (pcol[0] - mp, pcol[1] - mp, pcol[2] - mp)
            pn = math.sqrt(sum(v * v for v in pv))
            if pn <= 10:
                continue
            cos = sum(a * b for a, b in zip(cv, pv)) / (cn * pn)
            if cos < 0.6:
                continue
            chroma_p = max(pcol) - min(pcol)
            sat = 0.2 + 0.8 * min(1.0, (chroma_p + 1.0) / max(1.0, chroma_c))
            score = cos * sat
            if score > bestscore:
                bestscore = score
                bestcos = cos
                best = pi
        if best is not None:
            colors[si] = peaks[best][0]
            masks[si] = match_masks(raster, frame, bg, [colors[si]], opts,
                                    grid_rows, grid_cols)[0]
            warnings.append("series %r matched no pixels with %s; retried with the "
                            "observed colour %s (hue match %.2f, score %.2f)" % (
                                srec.get("name"), imgio.rgb_to_hex(c),
                                imgio.rgb_to_hex(colors[si]), bestcos, bestscore))
    glines = {"rows": sorted(grid_rows), "cols": sorted(grid_cols)}
    # pass 1: component stats & legend candidates
    swatch_cands = []
    for si in range(len(spec["series"])):
        if masks[si] is None or not any(masks[si]):
            continue
        _labels, comps = label_components(masks[si], w, h,
                                          x_lo=frame["x0"] - 2, x_hi=frame["x1"] + 3,
                                          y_lo=frame["y0"] - 2, y_hi=frame["y1"] + 3)
        allow_blob = ((spec["series"][si].get("type") or spec.get("chart_type")) == "scatter")
        for c in comps:
            if _is_swatch(c, frame, allow_blob=allow_blob):
                swatch_cands.append((si, c))
        del _labels
    meta_bbox = (spec.get("legend") or {}).get("bbox")
    legend_boxes, legend_loc = detect_legend_boxes(swatch_cands, frame, raster, dark, meta_bbox)
    if spec.get("legend", {}).get("location"):
        legend_loc = spec["legend"]["location"]
    boxes = legend_boxes + [[int(round(v)) for v in b] for b in (overrides_boxes or [])]
    pw = frame["x1"] - frame["x0"]
    ph = frame["y1"] - frame["y0"]
    plot_area = pw * ph
    results = []
    for si, s in enumerate(spec["series"]):
        mask = masks[si]
        typ = s.get("type") or spec.get("chart_type") or "line"
        refined_hex = imgio.rgb_to_hex(colors[si]) if colors[si] else None
        meta_hex = s.get("color_hex")
        raw_color = s.get("raw_color")
        # for the redraw prefer the colour mandated by meta when it is explicit
        # (hex / rgb list); named colours are drawn with the observed colour
        if meta_hex and (isinstance(raw_color, (list, tuple))
                         or (isinstance(raw_color, str) and raw_color.strip().startswith("#"))):
            display_hex = meta_hex
        else:
            display_hex = refined_hex or meta_hex
        rec = {"index": si, "name": s.get("name"), "type": typ,
               "color": colors[si], "color_hex": display_hex,
               "match_hex": refined_hex,
               "points": [], "bars": [], "stats": {}}
        if mask is None:
            warnings.append("series %r has no usable colour; skipped" % (s.get("name"),))
            results.append(rec)
            continue
        _clear_boxes(mask, w, h, boxes)
        labels, comps = label_components(mask, w, h,
                                         x_lo=frame["x0"] - 2, x_hi=frame["x1"] + 3,
                                         y_lo=frame["y0"] - 2, y_hi=frame["y1"] + 3)
        dropped = []
        if typ in ("line", "step", "area", "errorbar"):
            big = [c for c in comps if c["size"] >= 100 or c["w"] >= 0.2 * pw]
            keep = set()
            for c in comps:
                if big:
                    aspect = c["w"] / float(max(1, c["h"]))
                    if c["size"] < 0.006 * plot_area and c["w"] < 0.06 * pw \
                            and c["h"] < 0.06 * ph and aspect < 2.5:
                        dropped.append((c["id"], "compact-blob"))
                        continue
                    if c["size"] < 6:
                        dropped.append((c["id"], "speck"))
                        continue
                keep.add(c["id"])
            pts = _line_points(labels, comps, keep, frame, w, h, calx, caly, opts, warnings)
            rec["points"] = pts
            rec["stats"] = {"components": len(comps), "kept": len(keep),
                            "dropped": len(dropped)}
        elif typ == "scatter":
            pts = _scatter_points(comps, frame, w, h, calx, caly, opts)
            rec["points"] = pts
            rec["stats"] = {"components": len(comps)}
        elif typ == "bar":
            bars = []
            for c in comps:
                if c["h"] < 4 or c["w"] < 2 or c["size"] < 6:
                    continue
                if c["h"] <= 6 and c["w"] >= 3 * c["h"]:
                    continue
                # width profile: the bar body is the wide part; a thin whisker or
                # its caps above the bar (error bars) must not raise the value
                row_w = {}
                for yy in range(c["y0"], c["y1"] + 1):
                    base = yy * w
                    cnt = 0
                    for xx in range(c["x0"], c["x1"] + 1):
                        if labels[base + xx] == c["id"]:
                            cnt += 1
                    row_w[yy] = cnt
                if row_w:
                    maxw = max(row_w.values())
                    body_top = c["y0"]
                    if maxw >= 4:
                        for yy in range(c["y0"], c["y1"] + 1):
                            if row_w.get(yy, 0) >= 0.6 * maxw:
                                body_top = yy
                                break
                        c["top_y"] = body_top
                        c["body_w"] = maxw
                bars.append(c)
            rec["_bar_comps"] = bars
            rec["stats"] = {"components": len(comps), "bars": len(bars)}
        del labels
        results.append(rec)
    # bars: cross-series grouping, stacking, values
    bar_results = [r for r in results if r["type"] == "bar" and r.get("_bar_comps")]
    if bar_results:
        _finalize_bars(bar_results, spec, frame, calx, caly, warnings)
    for r in results:
        r.pop("_bar_comps", None)
    legend_entries = [{"name": r["name"], "color_hex": r["color_hex"] or "#1f77b4",
                       "type": r["type"]} for r in results]
    return {
        "bg": bg, "peaks": peaks, "colors": colors, "legend_boxes": legend_boxes,
        "legend_location": legend_loc, "excluded_boxes": [list(b) for b in (overrides_boxes or [])],
        "grid": glines, "series_results": results, "legend_entries": legend_entries,
        "frame": frame,
    }


def _finalize_bars(bar_results, spec, frame, calx, caly, warnings):
    comps = []
    for r in bar_results:
        for c in r["_bar_comps"]:
            comps.append((r["index"], c))
    if not comps:
        return
    ws = sorted(c["w"] for _, c in comps)
    medw = ws[len(ws) // 2]
    comps.sort(key=lambda t: t[1]["cx"])
    groups = []
    for si, c in comps:
        if groups and c["cx"] - groups[-1]["last"] <= 0.8 * max(medw, 3):
            g = groups[-1]
            g["items"].append((si, c))
            g["last"] = c["cx"]
        else:
            groups.append({"items": [(si, c)], "last": c["cx"]})
    # stacked?
    stacked = bool(spec.get("stacked"))
    if not stacked:
        multi = 0
        for g in groups:
            sis = {si for si, _ in g["items"]}
            if len(sis) >= 2:
                ivs = sorted((c["x0"], c["x1"]) for _, c in g["items"])
                if ivs[0][1] >= ivs[-1][0] + 0.25 * medw:
                    multi += 1
        if multi >= max(1, len(groups) // 2):
            stacked = True
    if stacked:
        warnings.append("bars: stacked layout detected (or specified); values are "
                        "segment heights and the figure stacks them")
    x_scale = (spec.get("x") or {}).get("scale")
    cats = spec.get("categories") or (spec.get("x") or {}).get("categories") or []
    cat_pixels = []
    xt = (spec.get("x") or {})
    if x_scale == "category":
        tp = xt.get("tick_pixels") or []
        if tp and len(tp) >= len(cats) and all(isinstance(p, (int, float)) for p in tp[:len(cats)]):
            cat_pixels = [float(p) for p in tp[:len(cats)]]
        elif cats:
            n = len(cats)
            cat_pixels = [frame["x0"] + (i + 0.5) * (frame["x1"] - frame["x0"]) / n
                          for i in range(n)]
    linear_y = caly.get("scale") != "log"
    zp = pixel_of(caly, 0.0) if linear_y else None
    y0f, y1f = frame["y0"], frame["y1"]
    zero_inside = zp is not None and (y0f + 1) < zp < (y1f - 1)
    if not zero_inside:
        zp = y1f
    by_series = {}
    for gi, g in enumerate(groups):
        cx = sum(c["cx"] for _, c in g["items"]) / len(g["items"])
        if x_scale == "category" and cats:
            if cat_pixels:
                k = min(range(len(cat_pixels)), key=lambda i: abs(cat_pixels[i] - cx))
                xval = cats[k]
            else:
                k = min(len(cats) - 1, int(gi))
                xval = cats[k]
        else:
            xv = value_at(calx, cx)
            if xv is None:
                continue
            xval = xv
        # order items by series index
        items = sorted(g["items"], key=lambda t: t[0])
        cum = 0.0
        for si, c in items:
            ytop = value_at(caly, c.get("top_y", c["y0"]))
            ybot = value_at(caly, c["y1"])
            if ytop is None or ybot is None:
                continue
            if stacked:
                val = ytop - ybot
                top_value = ytop
                base_value = ybot
            else:
                top_edge = c.get("top_y", c["y0"])
                if c["y1"] <= zp + 3:
                    val = ytop
                elif top_edge >= zp - 3:
                    val = ybot
                else:
                    val = ytop if abs(top_edge - zp) >= abs(c["y1"] - zp) else ybot
                top_value = val
                base_value = None
            rec = {"x": xval, "y": val, "center_px": cx,
                   "width_px": c.get("body_w", c["w"]),
                   "top_value": top_value, "base_value": base_value,
                   "x_px": cx}
            by_series.setdefault(si, []).append(rec)
    for r in bar_results:
        bars = by_series.get(r["index"], [])
        bars.sort(key=lambda b: (b["center_px"]))
        r["bars"] = bars
        r["points"] = [(b["x"], b["y"]) for b in bars]


# ---------------------------------------------------------------------------
# diagnostics overlay
# ---------------------------------------------------------------------------

def _draw_h(ov, x0, x1, y, col):
    w = ov.width
    yy = int(round(y))
    if yy < 0 or yy >= ov.height:
        return
    base = (yy * w) * 3
    for x in range(max(0, int(x0)), min(w, int(x1) + 1)):
        i = base + 3 * x
        ov.rgb[i] = col[0]
        ov.rgb[i + 1] = col[1]
        ov.rgb[i + 2] = col[2]


def _draw_v(ov, x, y0, y1, col):
    w, h = ov.width, ov.height
    xx = int(round(x))
    if xx < 0 or xx >= w:
        return
    for y in range(max(0, int(y0)), min(h, int(y1) + 1)):
        i = (y * w + xx) * 3
        ov.rgb[i] = col[0]
        ov.rgb[i + 1] = col[1]
        ov.rgb[i + 2] = col[2]


def _draw_box(ov, b, col, dash=6):
    x0, y0, x1, y1 = [int(round(v)) for v in b]
    step = dash * 2
    for x in range(x0, x1 + 1, step):
        _draw_h(ov, x, min(x + dash, x1), y0, col)
        _draw_h(ov, x, min(x + dash, x1), y1, col)
    for y in range(y0, y1 + 1, step):
        _draw_v(ov, x0, y, min(y + dash, y1), col)
        _draw_v(ov, x1, y, min(y + dash, y1), col)


def _draw_plus(ov, x, y, col, r=3):
    _draw_h(ov, x - r, x + r, y, col)
    _draw_v(ov, x, y - r, y + r, col)


def draw_overlay(raster, frame, ticks, extraction, path, calx=None, caly=None):
    ov = raster.copy()
    _draw_box(ov, [frame["x0"], frame["y0"], frame["x1"], frame["y1"]], (0, 150, 0), dash=8)
    for d in ticks.get("x", []):
        _draw_v(ov, d["pos"], frame["y1"], frame["y1"] + max(4, d.get("length", 4)), (220, 0, 220))
    for d in ticks.get("y", []):
        _draw_h(ov, frame["x0"] - max(4, d.get("length", 4)), frame["x0"], d["pos"], (220, 0, 220))
    for b in extraction.get("legend_boxes", []):
        _draw_box(ov, b, (255, 140, 0), dash=5)
    for b in extraction.get("excluded_boxes", []):
        _draw_box(ov, b, (255, 60, 60), dash=5)
    for rec in extraction.get("series_results", []):
        if rec.get("type") == "bar":
            for b in rec.get("bars", []):
                cx = b["center_px"]
                _draw_v(ov, cx, frame["y1"] - 8, frame["y1"], (0, 0, 0))
            continue
        pts = rec.get("points") or []
        if not pts:
            continue
        col = (0, 0, 0)
        for (xv, yv) in pts[:: max(1, len(pts) // 60)]:
            px = pixel_of(calx, xv)
            py = pixel_of(caly, yv)
            if px is None or py is None:
                continue
            _draw_plus(ov, px, py, col, 2)
    imgio.save_png(path, ov)


# ---------------------------------------------------------------------------
# SVG layout / report
# ---------------------------------------------------------------------------

def _nice_ticks(vmin, vmax, scale):
    if vmin is None or vmax is None or not math.isfinite(vmin) or not math.isfinite(vmax):
        return []
    lo, hi = (vmin, vmax) if vmin <= vmax else (vmax, vmin)
    if hi <= lo:
        return [lo]
    if scale == "log":
        if lo <= 0:
            return []
        k0 = int(math.floor(math.log10(lo)))
        k1 = int(math.ceil(math.log10(hi)))
        vals = [10.0 ** k for k in range(k0, k1 + 1) if lo * 0.999 <= 10.0 ** k <= hi * 1.001]
        if len(vals) < 2:
            vals = []
            for k in range(k0, k1 + 1):
                for m in (1, 2, 5):
                    v = m * 10.0 ** k
                    if lo * 0.999 <= v <= hi * 1.001:
                        vals.append(v)
        return vals
    span = hi - lo
    raw = span / 6.0
    mag = 10.0 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        step = m * mag
        if step >= raw:
            break
    k0 = int(math.ceil(lo / step - 1e-9))
    k1 = int(math.floor(hi / step + 1e-9))
    vals = []
    for k in range(k0, k1 + 1):
        vals.append(round(k * step, 12))
    return vals


def _axis_render(axis, cal, frame, which, warnings):
    label = axis.get("label") or ""
    scale = axis.get("scale") or "linear"
    ticks_out = []
    if scale == "category":
        cats = axis.get("categories") or []
        tpix = axis.get("tick_pixels") or []
        if tpix and len(tpix) >= len(cats):
            pixels = [float(p) for p in tpix[:len(cats)]]
        else:
            n = max(1, len(cats))
            p_lo, p_hi = (frame["x0"], frame["x1"]) if which == "x" else (frame["y0"], frame["y1"])
            pixels = [p_lo + (i + 0.5) * (p_hi - p_lo) / n for i in range(n)]
        for i, c in enumerate(cats):
            ticks_out.append({"value": str(c), "label": str(c),
                              "pixel": pixels[i] if i < len(pixels) else None})
        return {"label": label, "scale": "category", "categories": cats,
                "ticks": ticks_out}
    vals = [v for v in (axis.get("ticks") or []) if v is not None]
    labels = axis.get("tick_labels") or []
    if not vals:
        fv = cal.get("frame_values") or [None, None]
        vals = _nice_ticks(fv[0], fv[1], scale)
        labels = []
    auto_labels = not axis.get("tick_labels_explicit")
    if auto_labels or not labels or len(labels) != len(vals):
        labels = [fmt_tick(v, scale) for v in vals]
    p_lo, p_hi = cal.get("pixel_span") or (
        (frame["x0"], frame["x1"]) if which == "x" else (frame["y1"], frame["y0"]))
    lo_px, hi_px = min(p_lo, p_hi), max(p_lo, p_hi)
    for v, lab in zip(vals, labels):
        px = pixel_of(cal, v)
        if px is None:
            continue
        if px < lo_px - 1.5 or px > hi_px + 1.5:
            continue
        ticks_out.append({"value": v, "label": str(lab), "pixel": px})
    ticks_out.sort(key=lambda t: t["pixel"])
    return {"label": label, "scale": scale, "ticks": ticks_out}


def build_layout(spec, raster_or_size, frame, calx, caly, extraction):
    if hasattr(raster_or_size, "width"):
        W, H = raster_or_size.width, raster_or_size.height
    else:
        W, H = raster_or_size
    warnings = []
    xr = _axis_render(spec.get("x") or {}, calx, frame, "x", warnings)
    yr = _axis_render(spec.get("y") or {}, caly, frame, "y", warnings)
    series = []
    bars_out = []
    for r in extraction["series_results"]:
        rec = {"index": r["index"], "name": r["name"], "color_hex": r["color_hex"],
               "type": r["type"], "kind": "bar" if r["type"] == "bar" else "line"}
        if r["type"] == "bar":
            rec["bars"] = r.get("bars") or []
            bars_out.extend(rec["bars"])
        else:
            rec["points"] = r.get("points") or []
        series.append(rec)
    meta = {
        "source_image": spec.get("_image_name"),
        "skill": "%s %s" % (SKILL_NAME, SKILL_VERSION),
        "note": "estimated values digitized from a raster image",
        "calibration": {
            "x": {"method": calx.get("method"), "scale": calx.get("scale")},
            "y": {"method": caly.get("method"), "scale": caly.get("scale")},
        },
        "series": [{"name": r["name"], "type": r["type"], "points": len(r.get("points") or [])}
                   for r in extraction["series_results"]],
    }
    return {
        "width": W, "height": H, "frame": frame, "calx": calx, "caly": caly,
        "x": xr, "y": yr, "series": series, "bars": bars_out,
        "legend_entries": extraction.get("legend_entries") or [],
        "legend_location": extraction.get("legend_location"),
        "title": spec.get("name") or spec.get("title"),
        "metadata": meta,
        "note": ("Editable redraw reconstructed from raster curve image '%s'. "
                 "All text labels are <text> elements and data objects are SVG "
                 "vectors; values are estimates read from pixels."
                 % (spec.get("_image_name") or "image")),
    }


def _guess_contract_file(field, files):
    s = str(field).lower()
    if "csv" in s or "data" in s or "table" in s or "series" in s:
        if "data.csv" in files:
            return "data.csv"
    if ("svg" in s or "figure" in s or "plot" in s or "redraw" in s or "vector" in s
            or "chart" in s or "image" in s or "fig" in s):
        if "figure.svg" in files:
            return "figure.svg"
    if ("report" in s or "detail" in s or "log" in s or "info" in s
            or "diagnostic" in s or "summary" in s or "stat" in s or "metric" in s
            or "check" in s):
        if "digitize_report.json" in files:
            return "digitize_report.json"
    return None


def build_result(case_id, spec, out_dir, files, status, summary, limitations, errors=None):
    """Assemble result.json: case_id + contract fields + status/summary/limits."""
    contract = spec.get("output_contract") or {}
    mapped = {}
    for field, cspec in contract.items():
        val = None
        required = None
        if isinstance(cspec, dict):
            val = cspec.get("value") or cspec.get("path") or cspec.get("file") or cspec.get("name")
            required = cspec.get("required")
        elif isinstance(cspec, str):
            val = cspec
        if val is None:
            val = _guess_contract_file(field, files)
        else:
            val = str(val)
            base = os.path.basename(val)
            if base in files:
                # keep the contract's own value (filename or absolute path)
                if val not in files and not os.path.isabs(val):
                    val = base
            else:
                g = _guess_contract_file(field, files) or _guess_contract_file(val, files)
                if g:
                    val = g
        mapped[field] = val
        if required is True and val and os.path.basename(str(val)) not in files:
            errors = errors if errors is not None else []
            errors.append("required contract artifact missing: %s -> %s" % (field, val))
    result = {
        "case_id": case_id,
        "status": status,
        "skill": {"name": SKILL_NAME, "version": SKILL_VERSION},
        "outputs": {"data_csv": "data.csv", "figure_svg": "figure.svg",
                    "report": "digitize_report.json"},
        "data_csv": "data.csv",
        "figure_svg": "figure.svg",
        "files": sorted(files),
        "absolute_paths": {f: str(Path(out_dir) / f) for f in sorted(files)},
        "summary": summary,
        "limitations": list(limitations),
    }
    if errors:
        result["errors"] = errors
    for field, val in mapped.items():
        if field == "case_id":
            # case_id is authoritative; keep ours (from case.json/meta/image name)
            if not result.get("case_id") and val:
                result["case_id"] = val
            continue
        if field in result and field not in ("data_csv", "figure_svg"):
            result["recovery_" + field] = result[field]
        result[field] = val
    return result


# ---------------------------------------------------------------------------
# working-resolution downscale
# ---------------------------------------------------------------------------

def _resample_nn(r, scale):
    nw = max(8, int(round(r.width * scale)))
    nh = max(8, int(round(r.height * scale)))
    out = bytearray(nw * nh * 3)
    src = r.rgb
    w = r.width
    for y in range(nh):
        sy = min(r.height - 1, int((y + 0.5) / scale))
        srow = sy * w * 3
        drow = y * nw * 3
        for x in range(nw):
            sx = min(w - 1, int((x + 0.5) / scale))
            si = srow + 3 * sx
            di = drow + 3 * x
            out[di] = src[si]
            out[di + 1] = src[si + 1]
            out[di + 2] = src[si + 2]
    return imgio.Raster(nw, nh, out, source=r.source, format=r.format,
                        decoder=r.decoder + "+downscale")


def _scale_spec_pixels(spec, f):
    """Multiply pixel-space meta fields by f after downscaling."""
    if abs(f - 1.0) < 1e-9:
        return
    if spec.get("plot_bbox"):
        spec["plot_bbox"] = [v * f for v in spec["plot_bbox"]]
    for which in ("x", "y"):
        ax = spec.get(which) or {}
        if ax.get("tick_pixels"):
            ax["tick_pixels"] = [p * f if isinstance(p, (int, float)) else p
                                 for p in ax["tick_pixels"]]
        if ax.get("pixel_span"):
            ax["pixel_span"] = [p * f if isinstance(p, (int, float)) else p
                                for p in ax["pixel_span"]]
    if spec.get("legend", {}).get("bbox"):
        spec["legend"]["bbox"] = [v * f for v in spec["legend"]["bbox"]]


# ---------------------------------------------------------------------------
# main pipeline
# ---------------------------------------------------------------------------



def _normalise_pixel_hints(spec, w, h, warnings):
    """If meta/overrides give pixel positions as 0-1 fractions, scale them."""
    def fraction_set(vals):
        nums = [v for v in vals if isinstance(v, (int, float))]
        return bool(nums) and all(0.0 <= v <= 1.05 for v in nums) and len(nums) >= 2

    for which in ("x", "y"):
        ax = spec.get(which) or {}
        size = w if which == "x" else h
        tp = ax.get("tick_pixels") or []
        if tp and fraction_set(tp) and size > 20:
            if not (which == "x" and (ax.get("scale") == "category")):
                ax["tick_pixels"] = [v * size if isinstance(v, (int, float)) else v for v in tp]
                warnings.append("%s tick_pixels looked normalised (0-1); scaled by the "
                                "image size" % which)
        sp = ax.get("pixel_span")
        if sp and len(sp) == 2 and all(isinstance(v, (int, float)) and 0.0 <= v <= 1.05
                                       for v in sp) and size > 20:
            ax["pixel_span"] = [v * size for v in sp]
            warnings.append("%s pixel_span looked normalised (0-1); scaled by the image "
                            "size" % which)
    if spec.get("plot_bbox"):
        b = spec["plot_bbox"]
        if all(0.0 <= v <= 1.05 for v in b) and w > 20 and h > 20:
            spec["plot_bbox"] = [b[0] * w, b[1] * h, b[2] * w, b[3] * h]
            warnings.append("plot_bbox looked normalised (0-1); scaled by the image size")


def _find_inputs(input_dir, meta_path, image_path):
    meta_path = meta_path or None
    image_path = image_path or None
    if input_dir and os.path.isdir(input_dir):
        entries = sorted(os.listdir(input_dir))
        if meta_path is None:
            cands = [e for e in entries if re.search(r"meta", e, re.I) and e.lower().endswith(".json")]
            if not cands:
                cands = [e for e in entries if e.lower() in ("meta.json", "metadata.json")]
            if cands:
                meta_path = os.path.join(input_dir, cands[0])
        if image_path is None:
            for e in entries:
                if e.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff")):
                    image_path = os.path.join(input_dir, e)
                    break
    return image_path, meta_path


def run_digitize(image_path=None, meta_path=None, out_dir=".", work_dir=None,
                 overrides_path=None, case_path=None, input_dir=None, options=None):
    t_start = time.time()
    opts = dict(DEFAULT_OPTIONS)
    if options:
        opts.update({k: v for k, v in options.items() if v is not None})
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    work = Path(work_dir) if work_dir else (out.parent / "work")
    try:
        work.mkdir(parents=True, exist_ok=True)
    except Exception:
        work = out
    warnings = []
    limitations = []
    errors = []

    # locate inputs
    image_path, meta_path = _find_inputs(input_dir, meta_path, image_path)
    case = None
    if case_path and os.path.exists(case_path):
        case = _load_json(case_path)
    elif input_dir and os.path.exists(os.path.join(input_dir, "case.json")):
        case = _load_json(os.path.join(input_dir, "case.json"))
    meta = {}
    if meta_path and os.path.exists(meta_path):
        meta = _load_json(meta_path)
    if case and not meta:
        # case.json may embed the metadata
        for k in ("meta", "metadata", "input_meta", "meta_json", "chart_meta", "spec"):
            if isinstance(case.get(k), dict):
                meta = case[k]
                break
        if not meta:
            meta = {k: v for k, v in case.items()
                    if k not in ("output_contract", "case_id", "task", "task_md")}
    if meta is None:
        meta = {}
    if not isinstance(meta, dict):
        warnings.append("meta.json is not a JSON object; treating it as empty")
        meta = {}
    spec = metaspec.parse_meta(meta, case if isinstance(case, dict) else None)
    if not spec.get("case_id") and image_path:
        spec["case_id"] = os.path.splitext(os.path.basename(image_path))[0]
    # overrides
    ov = None
    ov_candidates = [overrides_path]
    if work is not None:
        ov_candidates.append(str(work / "digitize_overrides.json"))
    if input_dir:
        ov_candidates.append(os.path.join(input_dir, "digitize_overrides.json"))
    env_ov = os.environ.get("DIGITIZE_OVERRIDES")
    if env_ov:
        ov_candidates.insert(0, env_ov)
    for p in ov_candidates:
        if p and os.path.exists(p):
            ov = _load_json(p)
            if isinstance(ov, dict):
                break
    if isinstance(ov, dict):
        spec = metaspec.apply_overrides(spec, ov)
        if ov.get("exclude_boxes"):
            opts["_exclude_boxes"] = ov["exclude_boxes"]
        for k in ("max_points", "alpha_min", "perp_tol", "min_ink", "rdp_tol"):
            if k in ov and isinstance(ov[k], (int, float)):
                opts[k] = ov[k]
        if "diagnostics" in ov:
            opts["diagnostics"] = bool(ov["diagnostics"])
    warnings.extend(spec.get("warnings") or [])
    spec["_image_name"] = os.path.basename(image_path) if image_path else None

    # load image
    raster = None
    image_info = {}
    decode_error = None
    if image_path and os.path.exists(image_path):
        try:
            r0 = imgio.load_image(image_path)
            image_info = {"path": image_path, "width": r0.width, "height": r0.height,
                          "decoder": r0.decoder, "format": r0.format}
            raster = r0
        except Exception as exc:  # noqa: BLE001
            decode_error = str(exc)
            errors.append("image decode failed: %s" % exc)
            warnings.append("image could not be decoded (%s); writing a metadata-only "
                            "figure and an empty data.csv" % exc)
    elif not image_path:
        warnings.append("no image file was found; writing a metadata-only figure and "
                        "an empty data.csv")
    else:
        warnings.append("image file not found: %s" % image_path)
    if raster is not None:
        w, h = raster.width, raster.height
        max_px = int(opts.get("max_work_pixels", 3000000))
        if w * h > max_px:
            f = math.sqrt(max_px / float(w * h))
            warnings.append("image is large (%dx%d); working at %.0f%% resolution "
                            "for speed" % (w, h, f * 100))
            raster = _resample_nn(raster, f)
            _scale_spec_pixels(spec, f)
            image_info["working_width"] = raster.width
            image_info["working_height"] = raster.height

    # ---------------- degraded path (no raster) -----------------------------
    if raster is None:
        W, H = 900, 600
        frame = {"x0": 90.0, "y0": 70.0, "x1": 850.0, "y1": 520.0, "source": "default"}
        calx = _meta_only_cal(spec.get("x") or {}, frame, "x", warnings)
        caly = _meta_only_cal(spec.get("y") or {}, frame, "y", warnings)
        extraction = {"series_results": [
            {"index": s["index"], "name": s["name"], "type": s.get("type") or "line",
             "color": s.get("color"), "color_hex": s.get("color_hex"),
             "points": [], "bars": [], "stats": {}}
            for s in spec.get("series") or []],
            "legend_entries": [{"name": s["name"], "color_hex": s.get("color_hex") or "#1f77b4",
                               "type": s.get("type") or "line"} for s in spec.get("series") or []],
            "legend_location": (spec.get("legend") or {}).get("location"),
            "legend_boxes": [], "excluded_boxes": [], "peaks": [], "colors": [],
            "bg": (255, 255, 255)}
        layout = build_layout(spec, (W, H), frame, calx, caly, extraction)
        layout["metadata"]["degraded"] = True
        layout["metadata"]["reason"] = decode_error or "image unavailable"
        svg = svgplot.render_svg(layout)
        _write_outputs(out, spec, [], svg, warnings, limitations, errors,
                       image_info, frame, calx, caly, extraction, t_start, work,
                       status="degraded", layout=layout, opts=opts)
        return _last_summary

    w, h = raster.width, raster.height
    # normalise pixel hints that are given as fractions of the image size
    _normalise_pixel_hints(spec, w, h, warnings)
    # ---------------- frame -------------------------------------------------
    frame = None
    mbox = spec.get("plot_bbox")
    if mbox and len(mbox) == 4:
        bx = [float(v) for v in mbox]
        if all(0 <= v <= 1.5 for v in bx) and (bx[2] <= 1.5 and bx[3] <= 1.5):
            bx = [bx[0] * w, bx[1] * h, bx[2] * w, bx[3] * h]
        if 0 <= bx[0] < bx[2] <= w + 1 and 0 <= bx[1] < bx[3] <= h + 1:
            frame = {"x0": bx[0], "y0": bx[1], "x1": bx[2], "y1": bx[3],
                     "source": "meta_or_override", "bottom_spine": True,
                     "left_spine": True, "top_spine": True, "right_spine": True}
        else:
            warnings.append("plot bbox in meta/overrides is outside the image; ignored")
    if frame is None:
        dark = detect_dark(raster)
        Hl = [dict(l, y=l["pos"]) for l in find_lines(dark, w, h, "h", max(30, int(0.15 * w)), gap=2)]
        Vl = [dict(l, x=l["pos"]) for l in find_lines(dark, w, h, "v", max(30, int(0.15 * h)), gap=2)]
        frame = select_frame(Hl, Vl, w, h)
        if frame is None:
            # fallback: ink bounding box
            bg0 = estimate_bg(raster, {"x0": 0, "y0": 0, "x1": w, "y1": h})
            xs = []
            ys = []
            rgb = raster.rgb
            for y in range(0, h, 2):
                for x in range(0, w, 2):
                    i = (y * w + x) * 3
                    if abs(rgb[i] - bg0[0]) + abs(rgb[i + 1] - bg0[1]) + abs(rgb[i + 2] - bg0[2]) > 90:
                        xs.append(x)
                        ys.append(y)
            if xs:
                frame = {"x0": min(xs), "y0": min(ys), "x1": max(xs), "y1": max(ys),
                         "source": "ink_bbox"}
                warnings.append("could not detect axis spines; using the bounding box "
                                "of all non-background pixels as the plot frame - "
                                "verify with the diagnostic overlay / overrides")
            else:
                frame = {"x0": 0.1 * w, "y0": 0.1 * h, "x1": 0.9 * w, "y1": 0.9 * h,
                         "source": "default"}
                warnings.append("could not detect a plot frame; using a default "
                                "centred rectangle")
    # meta pixel spans override frame edges
    for which in ("x", "y"):
        span = (spec.get(which) or {}).get("pixel_span")
        if span and len(span) == 2 and all(isinstance(v, (int, float)) for v in span):
            s0, s1 = sorted(span)
            if which == "x":
                if abs(s0 - frame["x0"]) > 0.08 * max(1.0, frame["x1"] - frame["x0"]) or \
                        abs(s1 - frame["x1"]) > 0.08 * max(1.0, frame["x1"] - frame["x0"]):
                    warnings.append("x pixel_span from meta differs from the detected "
                                    "frame; using the meta span")
                frame["x0"], frame["x1"] = float(s0), float(s1)
            else:
                if abs(s0 - frame["y0"]) > 0.08 * max(1.0, frame["y1"] - frame["y0"]) or \
                        abs(s1 - frame["y1"]) > 0.08 * max(1.0, frame["y1"] - frame["y0"]):
                    warnings.append("y pixel_span from meta differs from the detected "
                                    "frame; using the meta span")
                frame["y0"], frame["y1"] = float(s0), float(s1)

    dark = detect_dark(raster)
    ticks = {"x": detect_ticks(raster, frame, "x", dark),
             "y": detect_ticks(raster, frame, "y", dark)}
    calx = calibrate_axis(spec.get("x") or {}, ticks["x"], frame, "x", warnings)
    caly = calibrate_axis(spec.get("y") or {}, ticks["y"], frame, "y", warnings)
    if (spec.get("x") or {}).get("scale") == "category":
        labels, pixels = category_positions(spec.get("x") or {}, ticks["x"], frame)
        spec["x"]["categories"] = labels
        spec["x"]["tick_pixels"] = pixels
        if labels:
            spec["categories"] = labels
        calx.update({"scale": "category", "a": 1.0, "b": 0.0, "method": "category_positions"})
        calx["frame_values"] = [0, len(labels) - 1] if labels else [0, 1]
    if (spec.get("y") or {}).get("scale") == "category":
        warnings.append("categorical y axis is not supported; y calibration falls "
                        "back to frame coordinates")
    # extraction
    exclude_boxes = opts.get("_exclude_boxes") or []
    extraction = extract_all(raster, spec, frame, calx, caly, opts, exclude_boxes, warnings)
    # data rows
    rows = []
    series_summary = []
    for r in extraction["series_results"]:
        if r["type"] == "bar":
            pts = [(b["x"], b["y"]) for b in (r.get("bars") or [])]
        else:
            pts = r.get("points") or []
        for (xv, yv) in pts:
            rows.append((r["name"], xv, yv))
        ys = [p[1] for p in pts if isinstance(p[1], (int, float))]
        xs = [p[0] for p in pts if isinstance(p[0], (int, float))]
        series_summary.append({
            "name": r["name"], "type": r["type"], "color": r["color_hex"],
            "points": len(pts),
            "x_min": min(xs) if xs else None, "x_max": max(xs) if xs else None,
            "y_min": min(ys) if ys else None, "y_max": max(ys) if ys else None,
            "stats": r.get("stats") or {},
        })
        if not pts:
            warnings.append("series %r: no data points recovered" % (r["name"],))
    # layout + svg
    layout = build_layout(spec, raster, frame, calx, caly, extraction)
    svg = svgplot.render_svg(layout)
    # status
    status = "completed"
    bad_methods = ("normalized_frame", "ticks_span_frame")
    if calx.get("method") in bad_methods or caly.get("method") in bad_methods:
        status = "partial"
    if spec.get("series") and any(s["points"] == 0 for s in series_summary):
        status = "partial"
    if not spec.get("series"):
        status = "partial"
    if frame.get("source") in ("ink_bbox", "default"):
        status = "partial"
    # optional diagnostics
    if opts.get("diagnostics", True):
        try:
            draw_overlay(raster, frame, ticks, extraction, str(work / "diagnostic_overlay.png"),
                         calx=calx, caly=caly)
        except Exception as exc:  # noqa: BLE001
            warnings.append("diagnostic overlay failed: %s" % exc)
    _write_outputs(out, spec, rows, svg, warnings, limitations, errors,
                   image_info, frame, calx, caly, extraction, t_start, work,
                   status=status, layout=layout, opts=opts, ticks=ticks)
    return _last_summary


_last_summary = {}


def _meta_only_cal(axis, frame, which, warnings):
    scale = axis.get("scale") or "linear"
    p_min, p_max = (frame["x0"], frame["x1"]) if which == "x" else (frame["y1"], frame["y0"])
    vals = [v for v in (axis.get("ticks") or []) if v is not None]
    vrange = axis.get("range")
    cal = {"scale": scale, "method": "meta_only", "tick_pairs": [],
           "detected_ticks": [], "pixel_span": [p_min, p_max], "residual": None,
           "warnings": []}
    if vrange and len(vrange) == 2:
        try:
            vmin, vmax = sorted([float(vrange[0]), float(vrange[1])])
        except (TypeError, ValueError):
            vmin = vmax = None
        if vmin is not None and p_max != p_min:
            if scale == "log" and vmin > 0 and vmax > 0:
                zmin, zmax = math.log10(vmin), math.log10(vmax)
                a = (zmax - zmin) / (p_max - p_min)
                b = zmin - a * p_min
            else:
                a = (vmax - vmin) / (p_max - p_min)
                b = vmin - a * p_min
            cal.update({"a": a, "b": b})
            cal["frame_values"] = [vmin, vmax]
            return cal
    if len(vals) >= 2:
        tv = [_transform(v, scale) for v in vals]
        tv = [t for t in tv if t is not None]
        if len(tv) >= 2 and max(tv) > min(tv):
            tmin, tmax = min(tv), max(tv)
            a = (tmax - tmin) / (p_max - p_min)
            b = tmin - a * p_min
            cal.update({"a": a, "b": b, "method": "meta_ticks_span_frame"})
            cal["frame_values"] = [vals[0], vals[-1]]
            return cal
    if scale == "height_fraction":
        a = 1.0 / (p_max - p_min)
        b = -a * p_min
        cal.update({"a": a, "b": b, "method": "height_fraction_frame"})
        cal["frame_values"] = [0.0, 1.0]
        return cal
    a = 1.0 / (p_max - p_min)
    b = -a * p_min
    cal.update({"a": a, "b": b, "method": "normalized_frame"})
    cal["frame_values"] = [0.0, 1.0]
    return cal


def _write_outputs(out, spec, rows, svg, warnings, limitations, errors, image_info,
                   frame, calx, caly, extraction, t_start, work, status, layout,
                   opts, ticks=None):
    global _last_summary
    out = Path(out)
    # data.csv
    buf = io.StringIO()
    wr = csv.writer(buf, lineterminator="\n")
    wr.writerow(["series", "x", "y"])
    for (sname, xv, yv) in rows:
        wr.writerow([sname, _fmt_num(xv), _fmt_num(yv)])
    (out / "data.csv").write_text(buf.getvalue(), encoding="utf-8")
    (out / "figure.svg").write_text(svg, encoding="utf-8")
    # report
    svg_text_count = svg.count("<text")
    svg_vec_count = svg.count("<path") + svg.count("<rect") + svg.count("<circle") + svg.count("<line")
    generic_limits = [
        "Recovered values are estimates read from the raster image; they are not the "
        "original measurements.",
        "Axes, colours and legend are reconstructed from meta.json and the image; "
        "typography/fonts may differ from the original plotting software.",
    ]
    lim = generic_limits + list(limitations)
    report = {
        "case_id": spec.get("case_id"),
        "status": status,
        "image": image_info,
        "meta_keys": spec.get("meta_keys") or [],
        "frame": {k: frame[k] for k in ("x0", "y0", "x1", "y1", "source") if k in frame},
        "background": imgio.rgb_to_hex(extraction.get("bg") or (255, 255, 255)),
        "calibration": {"x": _cal_summary(calx), "y": _cal_summary(caly)},
        "ticks_detected": {
            "x": [round(d["pos"], 2) for d in (ticks or {}).get("x", [])],
            "y": [round(d["pos"], 2) for d in (ticks or {}).get("y", [])],
        },
        "palette_peaks": [{"color": imgio.rgb_to_hex(c), "count": n}
                          for c, n in (extraction.get("peaks") or [])],
        "series": [{
            "name": r["name"], "type": r["type"], "color": r["color_hex"],
            "match_color": r.get("match_hex"),
            "points": len(r.get("points") or []), "bars": len(r.get("bars") or []),
            "stats": r.get("stats") or {},
        } for r in extraction.get("series_results", [])],
        "legend_boxes": extraction.get("legend_boxes") or [],
        "legend_location": extraction.get("legend_location"),
        "excluded_boxes": extraction.get("excluded_boxes") or [],
        "grid_lines": {"rows": (extraction.get("grid") or {}).get("rows", [])[:50],
                       "cols": (extraction.get("grid") or {}).get("cols", [])[:50]},
        "svg_stats": {"text_elements": svg_text_count, "vector_elements": svg_vec_count,
                      "raster_embedded": ("<image" in svg) or ("data:image" in svg),
                      "bytes": len(svg.encode("utf-8"))},
        "warnings": warnings,
        "limitations": lim,
        "timing_sec": round(time.time() - t_start, 2),
        "skill": {"name": SKILL_NAME, "version": SKILL_VERSION},
    }
    _write_json(out / "digitize_report.json", report)
    _write_json(work / "diagnostics.json", report)
    own = {"data.csv", "figure.svg", "digitize_report.json"}
    files = sorted(p.name for p in out.iterdir() if p.is_file() and p.name in own)
    summary = {
        "series": report["series"],
        "calibration": report["calibration"],
        "frame": report["frame"],
        "svg": report["svg_stats"],
        "status": status,
        "timing_sec": report["timing_sec"],
    }
    result = build_result(spec.get("case_id") or "unknown", spec, out, files, status,
                          summary, lim, errors=(errors or None))
    _write_json(out / "result.json", result)
    _last_summary = {"case_id": result.get("case_id"), "status": status,
                     "out_dir": str(out), "files": files,
                     "series": report["series"], "warnings": warnings,
                     "errors": errors, "svg": report["svg_stats"],
                     "calibration": report["calibration"]}


def _cal_summary(cal):
    if not cal:
        return {}
    return {
        "scale": cal.get("scale"), "method": cal.get("method"),
        "a": cal.get("a"), "b": cal.get("b"), "residual": cal.get("residual"),
        "frame_values": cal.get("frame_values"),
        "pixel_span": cal.get("pixel_span"),
        "tick_pairs": [list(p) for p in (cal.get("tick_pairs") or [])],
        "detected_ticks": [round(v, 2) for v in (cal.get("detected_ticks") or [])],
    }


if __name__ == "__main__":
    args = sys.argv[1:]
    print(run_digitize(*(args[:3]) if len(args) >= 3 else ()))
