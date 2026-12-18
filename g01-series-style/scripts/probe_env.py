#!/usr/bin/env python3
"""Probe the runtime for the G01 figure skill: rasterizers, fonts, PIL, dirs.

Usage:
    python3 scripts/probe_env.py [--work DIR] [--out JSON]

Writes <work>/env_report.json and prints a summary. Best-effort, never fails hard.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

FONT_HINTS = ("cjk", "noto", "hei", "song", "unicode", "wqy", "simsun", "ming",
              "pingfang", "sourcehan", "han-sans", "han-serif", "dejavu", "arial", "helvetica")


def probe() -> dict:
    mods = {}
    for m in ("PIL", "cairosvg", "svglib", "reportlab", "numpy", "matplotlib"):
        mods[m] = importlib.util.find_spec(m) is not None
    bins = {}
    for b in ("rsvg-convert", "inkscape", "resvg", "magick", "convert", "chromium",
              "google-chrome", "chromium-browser", "node", "python3"):
        bins[b] = shutil.which(b)
    fonts = []
    for d in ("/usr/share/fonts", "/usr/local/share/fonts", "/Library/Fonts",
              "/System/Library/Fonts", str(Path.home() / ".fonts"),
              "/usr/share/fonts/truetype", "/usr/share/fonts/opentype"):
        p = Path(d)
        if p.is_dir():
            for pat in ("*.ttf", "*.otf", "*.ttc"):
                for f in list(p.rglob(pat))[:80]:
                    fonts.append(str(f))
        if len(fonts) >= 120:
            break
    named = {}
    for key in ("cjk", "sans", "serif"):
        hit = [f for f in fonts if (key == "cjk" and any(h in Path(f).name.lower() for h in
               ("cjk", "noto", "hei", "song", "unicode", "wqy", "simsun", "ming", "pingfang",
                "sourcehan"))) or
               (key != "cjk" and key in Path(f).name.lower())]
        named[key] = hit[:3]
    cjk_fonts = [f for f in fonts if any(h in Path(f).name.lower() for h in
                  ("cjk", "noto", "hei", "song", "unicode", "wqy", "simsun", "ming", "pingfang",
                   "sourcehan"))]
    dirs = {}
    for d in ("/input", "/app", "/app/work", "/app/output", "/skills/weekly-skill"):
        p = Path(d)
        dirs[d] = {"exists": p.is_dir(), "writable": os.access(d, os.W_OK) if p.exists() else False}
    routes = []
    if bins.get("rsvg-convert"):
        routes.append("rsvg-convert")
    if bins.get("inkscape"):
        routes.append("inkscape")
    if bins.get("resvg"):
        routes.append("resvg")
    if bins.get("magick") or bins.get("convert"):
        routes.append("imagemagick")
    if mods.get("cairosvg"):
        routes.append("cairosvg")
    if mods.get("PIL"):
        routes.append("builtin-pillow-rasterizer")
    return {
        "python": sys.version.split()[0], "platform": sys.platform,
        "modules": mods, "binaries": bins,
        "fonts_found": len(fonts), "cjk_fonts": cjk_fonts[:8],
        "font_examples": {k: v for k, v in named.items()},
        "render_routes": routes,
        "primary_route": routes[0] if routes else "none (SVG only; install Pillow or rsvg-convert)",
        "dirs": dirs,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    rep = probe()
    out = Path(a.out) if a.out else Path(a.work) / "env_report.json"
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    print("python:", rep["python"], "| render routes:", ", ".join(rep["render_routes"]) or "none")
    print("primary:", rep["primary_route"], "| cjk fonts:", len(rep["cjk_fonts"]))
    print("report:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
