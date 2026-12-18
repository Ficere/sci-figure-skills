#!/usr/bin/env python3
"""read_case.py - inventory the case: contract, materials, provenance, text digests.

Usage:
  python3 scripts/read_case.py --input /input --work /app/work [--extract-material]

Outputs <work>/case_digest.json + <work>/materials_text.jsonl and prints a
compact report that tells the agent exactly what must be delivered and which
material lines are candidates for entities / steps / connections.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402


def extract_materials(input_dir, work):
    rows = []
    text_dir = Path(work) / "materials_text"
    core.ensure_dir(text_dir)
    for row in core.material_files(input_dir):
        p = Path(input_dir) / row["path"]
        text, how = core.load_text(p)
        out = {"path": row["path"], "kind": row["kind"], "bytes": row["bytes"],
               "sha256": row["sha256"], "extractor": how, "chars": len(text),
               "lines": len(text.splitlines())}
        if text:
            safe = row["path"].replace("/", "__")
            tpath = text_dir / (safe + ".txt")
            tpath.write_text(text, encoding="utf-8")
            out["text_dump"] = "materials_text/" + tpath.name
            # evidence candidate lines: numbered steps, equipment items, arrows
            cand = []
            for i, ln in enumerate(text.splitlines(), 1):
                if re.search(r"^\s*(\d+[.)、]|第?[一二三四五六七八九十]+[、.)]|[-*•]\s)", ln) \
                        or re.search(r"(→|->|→|连接|接|流入|流出|通过|加入|注入|孵育|离心|"
                                     r"培养|检测|保存|灭菌|称量|混合|加热|冷却|阶段|里程碑|"
                                     r"步骤|装置|仪器|设备|样品|试剂|耗材|管路|阀门|泵|"
                                     r"离心机|培养箱|显微镜|色谱|质谱|电泳|流量|温度|时间|"
                                     r"阶段|目标|输出|输入|前置|并行|完成|验收)", ln):
                    cand.append(i)
            out["candidate_lines"] = cand[:80]
        rows.append(out)
    (Path(work) / "materials_text.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--case", default="")
    ap.add_argument("--contract-out", default="")
    args = ap.parse_args()

    work = core.ensure_dir(args.work)
    input_dir = Path(args.input)
    case_path = Path(args.case) if args.case else input_dir / "case.json"
    case = core.read_json(case_path, {}) or {}
    task_md = input_dir / "task.md"
    task_text = task_md.read_text(encoding="utf-8", errors="replace") if task_md.exists() else ""

    case["_input_dir"] = str(input_dir)
    file_contract, result_fields = core.parse_contract(case)
    workorder = core.find_workorder(str(input_dir))
    core.write_json(work / "contract.json", {"files": file_contract,
                                             "result_fields": result_fields})

    files = core.discover_input_files(input_dir)
    materials = extract_materials(input_dir, work)

    # surface task-level requirements mentioned in task.md
    req = {
        "output_contract_mentioned": bool(file_contract or result_fields),
        "editable_source_mentioned": bool(re.search(r"(SVG|可编辑|editable|源文件|source file|draw\.io)",
                                                    task_text, re.I)),
        "pdf_mentioned": bool(re.search(r"\bPDF\b", task_text)),
        "png_mentioned": bool(re.search(r"\bPNG\b", task_text, re.I)),
        "legend_mentioned": bool(re.search(r"(图例|legend)", task_text, re.I)),
        "provenance_mentioned": bool(re.search(r"(来源|追溯|provenance|source)", task_text, re.I)),
        "uncertainty_mentioned": bool(re.search(r"(不确定|缺失|冲突|uncertain|missing|conflict)",
                                                task_text, re.I)),
    }

    digest = {
        "case_id": case.get("case_id") or case.get("id") or case.get("task_id") or "unknown-case",
        "case_keys": sorted(case.keys()),
        "task_present": task_md.exists(),
        "task_chars": len(task_text),
        "task_head": task_text[:1500],
        "output_contract_files": file_contract,
        "output_contract_result_fields": result_fields,
        "workorder_path": (workorder or {}).get("_workorder_path"),
        "workorder": workorder,
        "output_root": case.get("output_root") or "/app/output",
        "work_root": case.get("work_root") or "/app/work",
        "materials": materials,
        "files": files,
        "tasksignals": req,
        "case_preview": {k: case[k] for k in list(case.keys())[:40]
                         if not isinstance(case[k], (dict, list)) or len(json.dumps(case[k])) < 2000},
    }
    core.write_json(work / "case_digest.json", digest)

    print("== case digest ==")
    print("case_id    :", digest["case_id"])
    print("case keys  :", ", ".join(digest["case_keys"][:20]))
    print("task.md    :", digest["task_chars"], "chars")
    print("files      :", len(files))
    for m in materials:
        print("  material %-40s %-8s %8d bytes  lines=%s  extractor=%s"
              % (m["path"], m["kind"], m["bytes"], m.get("lines", "-"), m["extractor"]))
    print("contract   :", json.dumps({"files": file_contract,
                                          "result_fields": list(result_fields)},
                                         ensure_ascii=False)[:1500])
    if workorder:
        print("workorder  :", (workorder.get("_workorder_path") or "?"),
              "| keys:", ", ".join(list(workorder.keys())[:12]))
    print("signals    :", json.dumps(req, ensure_ascii=False))
    print("wrote", work / "case_digest.json")
    print("wrote", work / "materials_text.jsonl")
    return 0


if __name__ == "__main__":
    sys.exit(main())
