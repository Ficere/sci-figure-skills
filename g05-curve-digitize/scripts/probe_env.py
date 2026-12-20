#!/usr/bin/env python3
"""probe_env.py - report the runtime capabilities relevant to the digitizer.

Usage:  python3 scripts/probe_env.py [--work /app/work] [--json]
Writes <work>/env_report.json when --work is given.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import platform
import shutil
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def probe():
    mods = {}
    for name in ("PIL", "numpy", "matplotlib", "cv2", "cairosvg", "scipy"):
        try:
            m = importlib.import_module(name)
            mods[name] = getattr(m, "__version__", "present")
        except Exception:
            mods[name] = None
    tools = {}
    for exe in ("sips", "magick", "convert", "ffmpeg", "djpeg", "gm", "rsvg-convert",
                "inkscape", "resvg", "qrencode"):
        tools[exe] = shutil.which(exe)
    return {
        "python": sys.version.split()[0],
        "executable": sys.executable,
        "platform": platform.platform(),
        "zlib": zlib.ZLIB_VERSION,
        "modules": mods,
        "external_tools": tools,
        "image_routes": {
            "png": "stdlib-png (built in)" + (" + pillow" if mods.get("PIL") else ""),
            "jpeg": " + ".join([
                "pillow" if mods.get("PIL") else "stdlib-jpeg (built in)",
                "external converter" if any(tools.values()) else "no external converter",
                "fallback degraded result.json",
            ]),
        },
        "skill_root": str(ROOT),
        "skill_files": sorted(str(p.relative_to(ROOT)) for p in ROOT.rglob("*")
                              if p.is_file() and "__pycache__" not in p.parts),
        "writable": {"cwd": os.access(os.getcwd(), os.W_OK)},
        "notes": [
            "digitize.py only needs the Python 3 standard library.",
            "Pillow (if present) is used to decode JPEG faster; otherwise the built-in "
            "baseline JPEG decoder is used; external converters are the last resort.",
            "If the image cannot be decoded, digitize.py still writes result.json with "
            "status=degraded, an empty data.csv and a metadata-only figure.svg.",
        ],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    rep = probe()
    if a.work:
        try:
            w = Path(a.work)
            w.mkdir(parents=True, exist_ok=True)
            (w / "env_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1),
                                               encoding="utf-8")
            rep["written"] = str(w / "env_report.json")
        except Exception as exc:  # noqa: BLE001
            rep["written"] = "FAILED: %s" % exc
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print("python:", rep["python"], "| pillow:", rep["modules"].get("PIL"),
              "| numpy:", rep["modules"].get("numpy"))
        print("external converters:", [k for k, v in rep["external_tools"].items() if v] or "none")
        print("image routes:", rep["image_routes"])
        print("skill files:", len(rep["skill_files"]))
        if a.work:
            print("wrote", rep.get("written"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
