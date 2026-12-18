#!/usr/bin/env python3
"""Pixel-level helpers for reading figures (stdlib + optional Pillow).

Commands:
  inspect --img F            format, size, sha256
  stats   --img F            background color, dark-pixel fraction, luminance range
  crop    --img F --box x0,y0,x1,y1 [--scale 3] --out crop.png
  probe   --img F --at x,y   RGB/luminance at one pixel
  column  --img F --x N [--y0 A --y1 B] [--threshold 120]   dark-pixel runs on a vertical line
  row     --img F --y N [--x0 A --x1 B] [--threshold 120]   dark-pixel runs on a horizontal line
  bbox    --img F [--threshold 245]                          bounding box of non-background content

Crops are written only under --out (use /app/work, never /app/output: outputs must be text).
A "dark run" is where luminance < threshold; it helps find plotted curves / axis lines but
does not replace reading the crop visually. Always convert pixel positions to data values
with calibrate.py using tick positions you verified on the crop.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from imgio import clip_rows, image_info, read_image, write_png


def lum(px):
    r, g, b = px
    return 0.299 * r + 0.587 * g + 0.114 * b


def runs(vals, start, threshold):
    out, run_start = [], None
    for i, v in enumerate(vals):
        if v < threshold:
            if run_start is None:
                run_start = i
        elif run_start is not None:
            out.append((run_start + start, i - 1 + start))
            run_start = None
    if run_start is not None:
        out.append((run_start + start, len(vals) - 1 + start))
    return out


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("inspect"); p.add_argument("--img", required=True)
    p = sub.add_parser("stats"); p.add_argument("--img", required=True)
    p = sub.add_parser("crop"); p.add_argument("--img", required=True); p.add_argument("--box", required=True)
    p.add_argument("--scale", type=int, default=1); p.add_argument("--out", required=True)
    p = sub.add_parser("probe"); p.add_argument("--img", required=True); p.add_argument("--at", required=True)
    p = sub.add_parser("column"); p.add_argument("--img", required=True); p.add_argument("--x", type=int, required=True)
    p.add_argument("--y0", type=int, default=0); p.add_argument("--y1", type=int, default=0)
    p.add_argument("--threshold", type=float, default=120); p.add_argument("--min-run", type=int, default=1)
    p = sub.add_parser("row"); p.add_argument("--img", required=True); p.add_argument("--y", type=int, required=True)
    p.add_argument("--x0", type=int, default=0); p.add_argument("--x1", type=int, default=0)
    p.add_argument("--threshold", type=float, default=120); p.add_argument("--min-run", type=int, default=1)
    p = sub.add_parser("bbox"); p.add_argument("--img", required=True)
    p.add_argument("--threshold", type=float, default=245)
    a = ap.parse_args()
    img = Path(a.img)

    if a.cmd == "inspect":
        import hashlib
        info = image_info(img)
        info["sha256"] = hashlib.sha256(img.read_bytes()).hexdigest()
        for k, v in info.items():
            print(f"{k}: {v}")
        return

    if a.cmd == "crop":
        w, h, rows, _ = read_image(img)
        x0, y0, x1, y1 = (int(float(s)) for s in a.box.split(","))
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(w, x1), min(h, y1)
        if x1 <= x0 or y1 <= y0:
            raise SystemExit("empty crop box after clipping to image bounds")
        out_rows = clip_rows(rows, (x0, y0, x1, y1), max(1, a.scale))
        write_png(Path(a.out), (x1 - x0) * max(1, a.scale), (y1 - y0) * max(1, a.scale), out_rows)
        print(f"crop {x0},{y0},{x1},{y1} scale={a.scale} -> {a.out} "
              f"({(x1-x0)*max(1,a.scale)}x{(y1-y0)*max(1,a.scale)})")
        return

    w, h, rows, _ = read_image(img)

    if a.cmd == "stats":
        cnt = Counter()
        n_dark, lmin, lmax, total = 0, 255.0, 0.0, 0
        for y in range(0, h, max(1, h // 200)):
            for x in range(0, w, max(1, w // 200)):
                px = rows[y][x]
                cnt[px] += 1
                v = lum(px)
                n_dark += v < 128
                lmin, lmax = min(lmin, v), max(lmax, v)
                total += 1
        bg = cnt.most_common(1)[0][0] if cnt else (255, 255, 255)
        print(f"size: {w}x{h}")
        print(f"background_estimate_rgb: {bg}")
        print(f"dark_fraction_sampled: {n_dark/total:.3f}")
        print(f"luminance_range_sampled: {lmin:.1f}-{lmax:.1f}")
        return

    if a.cmd == "probe":
        x, y = (int(float(s)) for s in a.at.split(","))
        if not (0 <= x < w and 0 <= y < h):
            raise SystemExit(f"pixel outside image ({w}x{h})")
        px = rows[y][x]
        print(f"x={x} y={y} rgb={px} luminance={lum(px):.1f}")
        return

    if a.cmd == "column":
        y0, y1 = a.y0 or 0, a.y1 or h
        y0, y1 = max(0, y0), min(h, y1)
        if not (0 <= a.x < w):
            raise SystemExit("x outside image")
        vals = [lum(rows[y][a.x]) for y in range(y0, y1)]
        rs = runs(vals, y0, a.threshold)
        rs = [r for r in rs if r[1] - r[0] + 1 >= a.min_run]
        print(f"column x={a.x} y={y0}..{y1} threshold={a.threshold} dark_runs={len(rs)}")
        for s, e in rs:
            print(f"  y={s}..{e}  center={(s+e)/2:.1f}  len={e-s+1}")
        return

    if a.cmd == "row":
        x0, x1 = a.x0 or 0, a.x1 or w
        x0, x1 = max(0, x0), min(w, x1)
        if not (0 <= a.y < h):
            raise SystemExit("y outside image")
        vals = [lum(rows[a.y][x]) for x in range(x0, x1)]
        rs = runs(vals, x0, a.threshold)
        rs = [r for r in rs if r[1] - r[0] + 1 >= a.min_run]
        print(f"row y={a.y} x={x0}..{x1} threshold={a.threshold} dark_runs={len(rs)}")
        for s, e in rs:
            print(f"  x={s}..{e}  center={(s+e)/2:.1f}  len={e-s+1}")
        return

    if a.cmd == "bbox":
        x0, y0, x1, y1 = w, h, 0, 0
        for y in range(0, h, max(1, h // 600)):
            for x in range(0, w, max(1, w // 600)):
                if lum(rows[y][x]) < a.threshold:
                    x0, y0, x1, y1 = min(x0, x), min(y0, y), max(x1, x), max(y1, y)
        if x1 == 0 and y1 == 0:
            print("no content darker than threshold")
        else:
            print(f"content bbox: x={x0}..{x1} y={y0}..{y1} (sampled, approximate)")


if __name__ == "__main__":
    main()
