#!/usr/bin/env python3
"""probe_env.py - report what this runtime offers for apparatus/route diagrams.

Usage: python3 scripts/probe_env.py [--work /app/work]

Writes <work>/env_report.json and prints a compact human report. Run it once
at the start; never guess tool availability. The renderer's primary route is
Pillow; PDF prefers a vector converter and falls back to a 300dpi raster PDF.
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
import core  # noqa: E402
import figlib  # noqa: E402

TOOL_NAMES = ["python3", "python", "node", "rsvg-convert", "inkscape", "cairosvg",
              "magick", "convert", "gs", "pdftotext", "pdfinfo", "fc-list", "fc-match",
              "soffice", "libreoffice", "git"]
PY_MODULES = ["PIL", "numpy", "cairosvg", "reportlab", "svglib", "lxml", "docx",
              "pypdf", "PyPDF2", "fitz", "matplotlib", "yaml"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()

    rep = figlib.backend_report()
    rep["platform"] = platform.platform()
    rep["python"] = sys.version.split()[0]
    rep["executable"] = sys.executable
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

    if rep.get("pillow"):
        rep["png_route"] = "Pillow (primary)"
    elif rep.get("cairosvg") or any(rep["rasterizers"].get(k) for k in
                                     ("rsvg-convert", "inkscape", "magick", "convert")):
        rep["png_route"] = "SVG + external rasterizer"
    else:
        rep["png_route"] = "NO_RASTER_BACKEND"
    if rep.get("cairosvg") or any(rep["rasterizers"].get(k) for k in
                                   ("rsvg-convert", "inkscape")):
        rep["pdf_route"] = "vector (SVG->PDF)"
    elif rep.get("pillow"):
        rep["pdf_route"] = "raster 300dpi (Pillow)"
    else:
        rep["pdf_route"] = "NONE"
    rep["font_cjk_ok"] = bool(rep.get("font_cjk"))

    work = core.ensure_dir(args.work)
    core.write_json(work / "env_report.json", rep)

    print("== runtime ==")
    print("python      :", rep["python"], "|", rep["executable"])
    print("pillow      :", rep.get("pillow"), "| numpy:", rep.get("numpy"),
          "| lxml:", bool(mods.get("lxml")))
    print("png route   :", rep["png_route"])
    print("pdf route   :", rep["pdf_route"])
    print("CJK font    :", rep.get("font_cjk") or "(not found)")
    print("Latin font  :", rep.get("font_latin") or "(not found)")
    for t in ("rsvg-convert", "inkscape", "pdftotext", "fc-list", "soffice"):
        print("tool %-12s: %s" % (t, rep["tools"].get(t) or "-"))
    print("dirs        :", rep["dirs"], "| writable:", rep["writable"])
    if not rep.get("font_cjk"):
        print("WARN: no CJK font found; see SKILL.md 'environment fallback'.")
    print("wrote", work / "env_report.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
