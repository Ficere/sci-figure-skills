#!/usr/bin/env python3
"""扫描输入目录，猜测电池测试 CSV 与作图配置 JSON（只读、不执行输入）。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

JSON_HINTS = ("active_mass", "target_cycle", "retention", "coulombic", "ce_definition",
              "capacity_type", "figure_width", "missing", "profile_cycles", "step_map")
CSV_HINTS = ("cycle", "capacity", "voltage", "charge", "discharge", "循环", "容量", "工步")


def score_json(path: Path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return -10, None, []
    obj = data if isinstance(data, dict) else {}
    text = json.dumps(data, ensure_ascii=False).lower()
    hits = [h for h in JSON_HINTS if h in text]
    score = len(hits) * 2
    if "output_contract" in text or "case_id" in text:
        score -= 1
    return score, data, hits


def score_csv(path: Path):
    try:
        head = path.read_text(encoding="utf-8-sig", errors="replace")[:4000].lower()
    except Exception:
        return -10, []
    hits = [h for h in CSV_HINTS if h in head]
    return len(hits), hits


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    root = Path(args.input)
    rep = {"input": str(root), "exists": root.exists(), "jsons": [], "csvs": [], "others": [],
           "suggestion": {}}
    if root.exists():
        for p in sorted(root.rglob("*")):
            if not p.is_file():
                continue
            rel = str(p.relative_to(root))
            suf = p.suffix.lower()
            if suf == ".json":
                sc, data, hits = score_json(p)
                rep["jsons"].append({"path": rel, "score": sc, "hits": hits,
                                     "case_id": data.get("case_id") if isinstance(data, dict) else None,
                                     "keys": sorted(data.keys()) if isinstance(data, dict) else None,
                                     "has_output_contract": isinstance(data, dict) and "output_contract" in data})
            elif suf in (".csv", ".tsv", ".txt"):
                sc, hits = score_csv(p)
                rep["csvs"].append({"path": rel, "score": sc, "hits": hits})
            elif suf in (".md", ".yaml", ".yml", ".jsonl", ".svg"):
                rep["others"].append(rel)
    rep["jsons"].sort(key=lambda x: -x["score"])
    rep["csvs"].sort(key=lambda x: -x["score"])
    if rep["jsons"]:
        rep["suggestion"]["config"] = rep["jsons"][0]["path"]
    if rep["csvs"]:
        rep["suggestion"]["data_csv"] = rep["csvs"][0]["path"]
    text = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
