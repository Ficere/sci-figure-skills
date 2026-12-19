#!/usr/bin/env python3
"""扫描输入目录，猜测哪个 JSON 是技术要求、哪个 .py 是提供 make_figure() 的作图脚本。

只读文件、不执行输入脚本。输出建议命令，供 AI 核对后运行。
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

REQ_HINTS = ("file_name", "filename", "format", "width", "height", "dpi", "resolution",
             "color_mode", "compression", "font", "transparent", "line_width", "file_size",
             "figure_size", "physical")
SCRIPT_HINTS = ("make_figure", "import matplotlib", "matplotlib.pyplot", "plt.subplots", "Figure")


def score_json(path: Path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return -10, None, []
    text = json.dumps(data, ensure_ascii=False).lower()
    hits = [h for h in REQ_HINTS if h in text]
    score = len(hits)
    if "output_contract" in text or "case_id" in text:
        score -= 2  # 契约文件不是技术要求
    return score, data, hits


def score_script(path: Path):
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except Exception:
        return -10, []
    hits = [h for h in SCRIPT_HINTS if h in text]
    score = sum(2 if h == "make_figure" else 1 for h in hits)
    if "def make_figure" in text:
        score += 5
    return score, hits


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input", help="input directory (default /input)")
    ap.add_argument("--out", help="write JSON report here")
    args = ap.parse_args(argv)
    root = Path(args.input)
    report = {"input": str(root), "exists": root.exists(), "jsons": [], "scripts": [], "others": [],
              "suggestion": {}}
    if root.exists():
        for p in sorted(root.rglob("*")):
            if not p.is_file():
                continue
            rel = str(p.relative_to(root))
            if p.suffix.lower() == ".json":
                sc, data, hits = score_json(p)
                report["jsons"].append({"path": rel, "score": sc, "keys": sorted(data.keys()) if isinstance(data, dict) else None,
                                        "hits": hits, "case_id": data.get("case_id") if isinstance(data, dict) else None,
                                        "has_output_contract": isinstance(data, dict) and "output_contract" in data})
            elif p.suffix.lower() == ".py":
                sc, hits = score_script(p)
                report["scripts"].append({"path": rel, "score": sc, "hits": hits})
            elif p.suffix.lower() in (".md", ".txt", ".csv", ".tsv", ".jsonl", ".yaml", ".yml", ".svg"):
                report["others"].append(rel)
    report["jsons"].sort(key=lambda x: -x["score"])
    report["scripts"].sort(key=lambda x: -x["score"])
    if report["jsons"]:
        report["suggestion"]["requirements"] = report["jsons"][0]["path"]
    if report["scripts"]:
        report["suggestion"]["figure_script"] = report["scripts"][0]["path"]
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
