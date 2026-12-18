#!/usr/bin/env python3
"""Pixel <-> data coordinate calibration for figure reading (stdlib only).

Two-point calibration per axis:
  linear:  value = v1 + (pixel - p1) * (v2 - v1) / (p2 - p1)
  log:     log10(value) interpolates linearly between log10(v1) and log10(v2)

Usage:
  python3 calibrate.py --axis x --scale linear --p1 100 --v1 0 --p2 300 --v2 10 --pixel 200
  python3 calibrate.py --axis y --scale log --p1 100 --v1 1 --p2 300 --v2 100 --pixel 200
  python3 calibrate.py --check-json calibration.json --pixel 200,150

A `calibration.json` (optional, created by the agent) looks like:
  {"x": {"scale": "linear", "p1": 100, "v1": 0, "p2": 300, "v2": 10, "unit": "%"},
   "y": {"scale": "log", "p1": 400, "v1": 0.01, "p2": 50, "v2": 100, "unit": "a.u."}}
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def to_value(pixel, cal):
    p1, v1, p2, v2 = (float(cal[k]) for k in ("p1", "v1", "p2", "v2"))
    scale = cal.get("scale", "linear")
    if p2 == p1:
        raise ValueError("calibration pixels p1 and p2 must differ")
    frac = (float(pixel) - p1) / (p2 - p1)
    if scale == "linear":
        return v1 + frac * (v2 - v1)
    if scale == "log":
        if v1 <= 0 or v2 <= 0:
            raise ValueError("log-scale calibration values must be > 0")
        return 10 ** (math.log10(v1) + frac * (math.log10(v2) - math.log10(v1)))
    raise ValueError(f"unsupported scale {scale!r}; use linear|log")


def to_pixel(value, cal):
    p1, v1, p2, v2 = (float(cal[k]) for k in ("p1", "v1", "p2", "v2"))
    scale = cal.get("scale", "linear")
    if scale == "linear":
        if v2 == v1:
            raise ValueError("calibration values v1 and v2 must differ")
        frac = (float(value) - v1) / (v2 - v1)
    elif scale == "log":
        if float(value) <= 0 or v1 <= 0 or v2 <= 0:
            raise ValueError("log-scale values must be > 0")
        frac = (math.log10(float(value)) - math.log10(v1)) / (math.log10(v2) - math.log10(v1))
    else:
        raise ValueError(f"unsupported scale {scale!r}")
    return p1 + frac * (p2 - p1)


def precision(cal, pixel_uncertainty=0.5):
    """Value uncertainty for +-pixel_uncertainty pixels at p1 (linear/log)."""
    v0 = to_value(float(cal["p1"]) + pixel_uncertainty, cal)
    v1 = to_value(float(cal["p1"]) - pixel_uncertainty, cal)
    return abs(v0 - v1) / 2.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--axis", default="x")
    ap.add_argument("--scale", default="linear", choices=["linear", "log"])
    ap.add_argument("--p1", type=float)
    ap.add_argument("--v1", type=float)
    ap.add_argument("--p2", type=float)
    ap.add_argument("--v2", type=float)
    ap.add_argument("--pixel", default="")
    ap.add_argument("--value", type=float, default=None, help="inverse: value -> pixel")
    ap.add_argument("--check-json", default="")
    ap.add_argument("--pixel-uncertainty", type=float, default=0.5)
    a = ap.parse_args()

    if a.check_json:
        cfg = json.loads(Path(a.check_json).read_text(encoding="utf-8"))
        if a.pixel:
            px, py = (float(s) for s in a.pixel.split(","))
            for axis, p in (("x", px), ("y", py)):
                cal = cfg.get(axis)
                if not cal:
                    print(f"{axis}: no calibration")
                    continue
                v = to_value(p, cal)
                print(f"{axis}: pixel={p:g} -> value={v:.6g} {cal.get('unit','')} "
                      f"(scale={cal.get('scale','linear')}, +-{precision(cal, a.pixel_uncertainty):.3g})")
        else:
            print(json.dumps(cfg, ensure_ascii=False, indent=2))
        return

    if a.p1 is None or a.p2 is None or a.v1 is None or a.v2 is None:
        raise SystemExit("need --p1 --v1 --p2 --v2 (or --check-json)")
    cal = {"scale": a.scale, "p1": a.p1, "v1": a.v1, "p2": a.p2, "v2": a.v2}
    if a.value is not None:
        print(f"pixel={to_pixel(a.value, cal):.3f}")
        return
    if not a.pixel:
        raise SystemExit("need --pixel or --value")
    v = to_value(float(a.pixel), cal)
    print(f"{a.axis}: pixel={float(a.pixel):g} -> value={v:.6g} "
          f"(calibration {a.scale}: p1={a.p1:g}->v1={a.v1:g}, p2={a.p2:g}->v2={a.v2:g})")
    print(f"uncertainty(+/-{a.pixel_uncertainty}px) ~ {precision(cal, a.pixel_uncertainty):.4g}")


if __name__ == "__main__":
    main()
