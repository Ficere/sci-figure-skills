#!/usr/bin/env python3
"""probe_env.py — 10-second environment probe for the diagram skill.

Reports Python, Pillow, vector converters, CJK font availability and the
recommended render route.  Never fails hard: missing pieces are reported so
SKILL.md's degradation notes can be followed.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import diagramlib as dl  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    info = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "executable": sys.executable,
        "modules": {},
        "converters": {},
        "fonts": {},
    }
    for mod in ("PIL", "numpy", "cairosvg", "fitz", "docx", "matplotlib"):
        try:
            m = __import__(mod)
            info["modules"][mod] = getattr(m, "__version__", "present")
        except Exception:
            info["modules"][mod] = None
    for tool in ("rsvg-convert", "inkscape", "magick", "convert", "pdftotext", "python3"):
        info["converters"][tool] = shutil.which(tool)
    fb = dl.FontBook()
    info["fonts"] = {"regular": fb.regular, "bold": fb.bold, "italic": fb.italic,
                     "cjk": fb.cjk, "has_pillow": fb.has_pil}
    if fb.has_pil:
        route = "PIL (Pillow) direct raster + built-in SVG writer"
    else:
        route = "SVG only (Pillow missing: no PNG/TIFF; PDF only via rsvg-convert/inkscape/cairosvg)"
    info["render_route"] = route
    info["pdf_route"] = ("cairosvg vector" if info["modules"].get("cairosvg") else
                         "rsvg-convert vector" if info["converters"].get("rsvg-convert") else
                         "inkscape vector" if info["converters"].get("inkscape") else
                         ("Pillow raster PDF fallback" if fb.has_pil else "unavailable"))
    info["warnings"] = []
    if not fb.cjk:
        info["warnings"].append("No CJK-capable font found: Chinese labels may render as boxes in PNG. "
                                "Set SCI_FIG_CJK_FONT=/path/to/NotoSansCJK.ttc (SVG still carries the text).")
    if not fb.bold:
        info["warnings"].append("No bold font found: bold labels drawn with regular weight.")
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    out = Path(args.out) if args.out else work / "env_report.json"
    out.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print("render route:", route)
    print("pdf route:   ", info["pdf_route"])
    print("fonts:       ", json.dumps(info["fonts"], ensure_ascii=False))
    for w in info["warnings"]:
        print("WARN:", w)
    print("env report:  ", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
