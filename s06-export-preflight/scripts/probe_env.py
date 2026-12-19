#!/usr/bin/env python3
"""运行时环境侦察：Python / matplotlib / Pillow / 外部渲染器 / 字体。"""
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
    ap.add_argument("--out", help="write JSON report here")
    args = ap.parse_args(argv)
    os.makedirs(args.work, exist_ok=True)
    report = {"python": sys.version, "platform": platform.platform(), "executable": sys.executable}
    for mod in ("matplotlib", "numpy", "PIL", "scipy", "pandas"):
        try:
            m = __import__(mod)
            report[mod] = getattr(m, "__version__", "installed")
        except Exception as exc:
            report[mod] = f"unavailable: {type(exc).__name__}"
    report["tools"] = {name: shutil.which(name) for name in ("gs", "pdftoppm", "pdftocairo", "pdfinfo",
                                                             "mutool", "rsvg-convert", "inkscape",
                                                             "convert", "magick", "fc-list")}
    # 字体
    fonts = []
    cjk_candidates = ["Arial", "Arial Unicode MS", "Helvetica", "Times New Roman", "SimSun", "SimHei",
                      "Microsoft YaHei", "PingFang SC", "Songti SC", "Heiti SC", "STSong", "STHeiti",
                      "Hiragino Sans GB", "Noto Sans CJK SC", "Noto Serif CJK SC", "Source Han Sans SC",
                      "Source Han Serif SC", "WenQuanYi Zen Hei", "DejaVu Sans", "Liberation Sans"]
    try:
        from matplotlib import font_manager
        available = sorted({f.name for f in font_manager.fontManager.ttflist})
        report["font_count"] = len(available)
        report["fonts_found"] = {n: (n in available) for n in cjk_candidates}
        for n in ("Arial", "SimSun", "PingFang SC", "DejaVu Sans"):
            try:
                report.setdefault("font_files", {})[n] = font_manager.findfont(n, fallback_to_default=False)
            except Exception:
                pass
        fonts = available
    except Exception as exc:
        report["font_error"] = str(exc)
    report["cjk_fonts_available"] = [n for n in cjk_candidates if n in fonts and n in
                                     ("Arial Unicode MS", "PingFang SC", "Songti SC", "Heiti SC", "STSong",
                                      "STHeiti", "Hiragino Sans GB", "Noto Sans CJK SC", "Noto Serif CJK SC",
                                      "Source Han Sans SC", "Source Han Serif SC", "SimSun", "SimHei",
                                      "Microsoft YaHei", "WenQuanYi Zen Hei")]
    report["render_routes"] = {
        "tiff": "Pillow" if str(report.get("PIL", "")).startswith(("unavailable",)) is False else "stdlib fallback",
        "pdf_render": "pdftoppm/gs (if present)" if (report["tools"].get("pdftoppm") or report["tools"].get("gs")) else "structure-only",
        "eps_render": "gs (if present)" if report["tools"].get("gs") else "structure-only",
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
