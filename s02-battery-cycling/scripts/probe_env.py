#!/usr/bin/env python3
"""运行时环境侦察（S02）：Python、Pillow（预览可选）、SVG 光栅器、字体。"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    os.makedirs(args.work, exist_ok=True)
    rep = {"python": sys.version, "platform": platform.platform(), "executable": sys.executable}
    for mod in ("PIL", "matplotlib", "numpy", "pandas", "cairosvg"):
        try:
            m = __import__(mod)
            rep[mod] = getattr(m, "__version__", "installed")
        except Exception as exc:
            rep[mod] = f"unavailable: {type(exc).__name__}"
    rep["tools"] = {n: shutil.which(n) for n in ("rsvg-convert", "inkscape", "chromium", "google-chrome",
                                                 "wkhtmltoimage", "convert", "magick")}
    rep["preview_route"] = "Pillow built-in rasterizer (approximate)" if str(rep.get("PIL", "")).startswith("unavailable") is False else "no preview (SVG still delivered)"
    text = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
