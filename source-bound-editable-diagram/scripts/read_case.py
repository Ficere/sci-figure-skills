#!/usr/bin/env python3
"""read_case.py — inventory /input, read the output contract and task hints.

Writes:
  <work>/case_inventory.json   files + hashes + parsed case.json + contract keys + hints
  <work>/contract.json         {key: description} skeleton to fill / map in finalize

Usage:
  python3 read_case.py --input /input --work /app/work
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import diagramlib as dl  # noqa: E402

TEXT_EXT = {".md", ".txt", ".json", ".csv", ".tsv", ".yaml", ".yml", ".rst", ".tex",
            ".xml", ".html", ".py", ".svg", ".js", ".css", ".bib"}


def classify(path: Path):
    ext = path.suffix.lower()
    if ext in TEXT_EXT:
        return "text"
    if ext in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".gif", ".webp", ".bmp"):
        return "image"
    if ext == ".pdf":
        return "pdf"
    if ext in (".docx", ".pptx", ".xlsx"):
        return "office"
    return "binary"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    inp = Path(args.input)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)

    files = []
    if inp.exists():
        for p in sorted(inp.rglob("*")):
            if not p.is_file() or p.name.startswith("."):
                continue
            rel = str(p.relative_to(inp))
            files.append({
                "path": rel,
                "bytes": p.stat().st_size,
                "kind": classify(p),
                "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
            })

    case = {}
    case_path = None
    for cand in (inp / "case.json", inp / "input" / "case.json"):
        if cand.exists():
            case_path = cand
            break
    if case_path is None:
        hits = sorted(inp.rglob("case.json"))
        if hits:
            case_path = hits[0]
    if case_path:
        try:
            case = json.loads(case_path.read_text(encoding="utf-8"))
        except Exception as exc:
            print("WARN: case.json parse failed:", exc)

    contract = case.get("output_contract") if isinstance(case, dict) else None
    if not isinstance(contract, dict):
        contract = {}
        # try to find an output-contract markdown / json resource
        for p in list(inp.rglob("*output*contract*")) + list(inp.rglob("*contract*.json")):
            if p.is_file() and p.suffix.lower() in (".md", ".txt", ".json"):
                txt = dl.read_text(p) or ""
                try:
                    obj = json.loads(txt)
                    if isinstance(obj, dict):
                        contract = obj.get("output_contract", obj)
                except Exception:
                    pass
                break

    task_text = ""
    for name in ("task.md", "TASK.md"):
        p = case_path.parent / name if case_path else inp / name
        if p.exists():
            task_text += (dl.read_text(p) or "")
            break
    for p in inp.glob("*.md"):
        if p.name.lower() != "task.md":
            task_text += "\n" + (dl.read_text(p) or "")
    task_text += "\n" + (dl.read_text(case_path) or "") if case_path else ""

    hints = {
        "orientation": [],
        "formats": [],
        "figures": [],
        "keywords": [],
    }
    low = task_text.lower()
    for word, label in (("portrait", "portrait"), ("竖版", "portrait"), ("纵向", "portrait"),
                        ("landscape", "landscape"), ("横版", "landscape"), ("横向", "landscape")):
        if word in low and label not in hints["orientation"]:
            hints["orientation"].append(label)
    for fmt in ("svg", "pdf", "png", "tiff", "eps"):
        if re.search(r"(?<![a-z])" + fmt + r"(?![a-z])", low):
            hints["formats"].append(fmt)
    hints["figures"] = sorted(set(re.findall(r"\b(?:figure|fig\.?)\s*([0-9]{1,3}[a-z]?)\b", low)))[:12]
    for kw in ("editable", "可编辑", "legend", "图例", "provenance", "来源", "scale bar", "比例尺",
               "subfigure", "子图", "source data", "数据表", "relationship", "关系", "workorder"):
        if kw in low:
            hints["keywords"].append(kw)

    materials = [f for f in files if f["kind"] == "text" and f["path"] not in (
        "case.json", "task.md", "TASK.md", "SKILL.md", "SUBMISSION.md") and "contract" not in f["path"].lower()]

    inventory = {
        "input_dir": str(inp),
        "case_path": str(case_path) if case_path else None,
        "case_id": (case or {}).get("case_id") if isinstance(case, dict) else None,
        "case_keys": list(case.keys()) if isinstance(case, dict) else [],
        "output_contract_keys": list(contract.keys()),
        "output_contract": contract,
        "task_instruction": (case or {}).get("task_instruction") if isinstance(case, dict) else None,
        "files": files,
        "materials": materials,
        "hints": hints,
    }
    (work / "case_inventory.json").write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8")
    skeleton = {k: (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))
                for k, v in contract.items()}
    (work / "contract.json").write_text(json.dumps(skeleton, ensure_ascii=False, indent=2), encoding="utf-8")

    print("case_id:", inventory["case_id"])
    print("input files:", len(files), "| material text files:", len(materials))
    for f in materials[:40]:
        print(f"  - {f['path']} ({f['bytes']} B)")
    print("output_contract keys:", inventory["output_contract_keys"] or "(none found)")
    print("task hints:", json.dumps(hints, ensure_ascii=False))
    print("->", work / "case_inventory.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
