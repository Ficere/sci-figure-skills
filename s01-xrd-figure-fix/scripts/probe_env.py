#!/usr/bin/env python3
"""运行时环境侦察（S01）：Python、XML 标准库、Pillow/光栅器（仅用于 PNG 再导出降级）。"""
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
    for mod in ("PIL", "cairosvg", "matplotlib", "numpy"):
        try:
            m = __import__(mod)
            rep[mod] = getattr(m, "__version__", "installed")
        except Exception as exc:
            rep[mod] = f"unavailable: {type(exc).__name__}"
    rep["tools"] = {n: shutil.which(n) for n in ("rsvg-convert", "inkscape", "gs", "magick", "convert", "cairosvg")}
    rep["notes"] = [
        "主路径：XML 解析/修改用标准库 xml.etree；PNG 由图稿包自带 tools/svg2png.py 生成",
        "Pillow/rsvg/inkscape/cairosvg 仅作为 svg2png.py 不可用时的降级光栅器",
        "所有修复依据 data.json；不改曲线几何",
    ]
    text = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
