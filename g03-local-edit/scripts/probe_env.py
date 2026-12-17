#!/usr/bin/env python3
"""probe_env.py - report what this runtime offers for figure work.

Usage:  python3 /skills/weekly-skill/scripts/probe_env.py [--work /app/work]

Writes <work>/env_report.json and prints a compact human report.  Run this
once at the start; never guess tool availability.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figlib  # noqa: E402

TOOL_NAMES = [
    "python3", "python", "node", "convert", "magick", "rsvg-convert", "inkscape",
    "chromium", "chromium-browser", "google-chrome", "chromium-browser-stable",
    "tesseract", "pdftoppm", "fc-list", "fc-match", "git",
]
PY_MODULES = [
    "PIL", "numpy", "matplotlib", "cairosvg", "cv2", "pytesseract", "easyocr",
    "paddleocr", "skimage", "scipy", "reportlab", "svglib",
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()

    rep = figlib.backend_report()
    rep["platform"] = platform.platform()
    rep["cwd"] = os.getcwd()
    rep["tools"] = {t: shutil.which(t) or "" for t in TOOL_NAMES}
    mods = {}
    for m in PY_MODULES:
        try:
            mod = __import__(m)
            mods[m] = getattr(mod, "__version__", "present")
        except Exception:
            mods[m] = ""
    rep["modules"] = mods
    rep["dirs"] = {p: os.path.isdir(p) for p in ("/input", "/app/work", "/app/output",
                                                 "/skills/weekly-skill")}
    rep["writable"] = {}
    for p in ("/app/work", "/app/output"):
        try:
            os.makedirs(p, exist_ok=True)
            probe = os.path.join(p, ".write_probe")
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write("ok")
            os.remove(probe)
            rep["writable"][p] = True
        except Exception:
            rep["writable"][p] = False

    # recommended rendering route
    if rep["pillow"]:
        route = "PIL (primary)"
    elif rep["cairosvg"] or rep["rasterizers"].get("rsvg-convert") or \
            rep["rasterizers"].get("inkscape") or rep["rasterizers"].get("magick") or \
            rep["rasterizers"].get("convert"):
        route = "SVG + external rasterizer"
    else:
        route = "NO_RASTER_BACKEND"
    rep["render_route"] = route
    if rep["font_cjk"]:
        rep["font_cjk_ok"] = True
    else:
        rep["font_cjk_ok"] = False

    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    figlib.write_json(work / "env_report.json", rep)

    print("== runtime ==")
    print("python      :", rep["python"], "|", rep["executable"])
    print("pillow      :", rep["pillow"], "| numpy:", rep["numpy"],
          "| matplotlib:", bool(mods.get("matplotlib")))
    print("render route:", route)
    print("CJK font    :", rep["font_cjk"] or "(not found)")
    print("Latin font  :", rep["font_latin"] or "(not found)")
    for t in ("rsvg-convert", "inkscape", "magick", "convert", "tesseract",
              "node", "chromium"):
        print("tool %-12s: %s" % (t, rep["tools"].get(t) or "-"))
    print("OCR modules : pytesseract=%s easyocr=%s paddleocr=%s"
          % (bool(mods.get("pytesseract")), bool(mods.get("easyocr")),
             bool(mods.get("paddleocr"))))
    print("dirs        :", rep["dirs"], "writable:", rep["writable"])
    print("wrote", work / "env_report.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
