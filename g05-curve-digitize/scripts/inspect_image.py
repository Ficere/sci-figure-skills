#!/usr/bin/env python3
"""inspect_image.py - diagnose one curve image before/after digitizing.

Usage:
  python3 scripts/inspect_image.py --image /input/figure.png [--meta /input/meta.json]
        [--out /app/work/image_report.json] [--overlay /app/work/inspect_overlay.png]

Reports image size/decoder, the detected plot frame, background colour, tick
marks found on both axes, grid lines, dominant palette colours and (with
--meta) the calibration that digitize.py would choose plus a preview of the
number of data-like components per series.  An optional overlay marks the
frame (green), tick marks (magenta), palette/GUI hints.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import digitlib   # noqa: E402
import imgio      # noqa: E402
import metaspec   # noqa: E402


def inspect(image_path, meta_path=None):
    r = imgio.load_image(image_path)
    w, h = r.width, r.height
    dark = digitlib.detect_dark(r)
    Hl = [dict(l, y=l["pos"]) for l in digitlib.find_lines(dark, w, h, "h", max(30, int(0.15 * w)), gap=2)]
    Vl = [dict(l, x=l["pos"]) for l in digitlib.find_lines(dark, w, h, "v", max(30, int(0.15 * h)), gap=2)]
    frame = digitlib.select_frame(Hl, Vl, w, h)
    rep = {"image": {"path": str(image_path), "width": w, "height": h,
                     "format": r.format, "decoder": r.decoder},
           "warnings": []}
    if not frame:
        rep["frame"] = None
        rep["warnings"].append("no axis spines detected")
        rep["frame_candidates"] = {
            "horizontal_lines": [[round(l["y"], 1), l["start"], l["end"]] for l in Hl][:12],
            "vertical_lines": [[round(l["x"], 1), l["start"], l["end"]] for l in Vl][:12],
        }
        return rep, r, None, None
    rep["frame"] = {k: round(float(frame[k]), 2) for k in ("x0", "y0", "x1", "y1")}
    rep["frame"]["source"] = frame.get("source")
    rep["spines"] = {k: bool(frame.get(k)) for k in
                     ("bottom_spine", "top_spine", "left_spine", "right_spine")}
    bg = digitlib.estimate_bg(r, frame)
    rep["background"] = imgio.rgb_to_hex(bg)
    ticks = {"x": digitlib.detect_ticks(r, frame, "x", dark),
             "y": digitlib.detect_ticks(r, frame, "y", dark)}
    rep["ticks_detected"] = {k: [{"pos": round(t["pos"], 2), "length": t["length"]} for t in v]
                             for k, v in ticks.items()}
    rows, cols = digitlib.detect_gridlines(r, frame, bg)
    rep["grid_lines"] = {"rows": sorted(rows)[:40], "cols": sorted(cols)[:40]}
    peaks = digitlib.infer_palette(r, frame, bg, 10)
    rep["palette_peaks"] = [{"color": imgio.rgb_to_hex(c), "count": n} for c, n in peaks]
    spec = None
    if meta_path:
        meta = metaspec.load_json(meta_path) if str(meta_path).endswith(".json") else None
        spec = metaspec.parse_meta(meta or {}, None)
        warns = []
        calx = digitlib.calibrate_axis(spec["x"], ticks["x"], frame, "x", warns)
        caly = digitlib.calibrate_axis(spec["y"], ticks["y"], frame, "y", warns)
        rep["calibration"] = {"x": digitlib._cal_summary(calx),
                              "y": digitlib._cal_summary(caly)}
        rep["series"] = [{"name": s["name"], "type": s["type"], "color": s.get("color_hex")}
                         for s in spec.get("series") or []]
        if spec.get("series"):
            colors = digitlib.resolve_series_colors(spec, peaks, warns)
            rep["resolved_match_colors"] = [imgio.rgb_to_hex(c) if c else None for c in colors]
        rep["warnings"].extend(warns)
        rep["parsed_meta"] = {"x": {k: spec["x"].get(k) for k in
                                    ("label", "scale", "ticks", "tick_pixels", "range")},
                              "y": {k: spec["y"].get(k) for k in
                                    ("label", "scale", "ticks", "tick_pixels", "range")},
                              "categories": spec.get("categories"),
                              "chart_type": spec.get("chart_type")}
    return rep, r, frame, ticks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--meta", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--overlay", default=None)
    a = ap.parse_args()
    rep, r, frame, ticks = inspect(a.image, a.meta)
    if a.overlay and frame and ticks:
        try:
            extraction = {"legend_boxes": [], "excluded_boxes": [], "series_results": []}
            digitlib.draw_overlay(r, frame, ticks, extraction, a.overlay)
            rep["overlay"] = a.overlay
        except Exception as exc:  # noqa: BLE001
            rep["warnings"].append("overlay failed: %s" % exc)
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    if a.out:
        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
