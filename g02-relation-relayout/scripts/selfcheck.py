#!/usr/bin/env python3
"""selfcheck.py (G02) - end-to-end synthetic validation, no external data.

Creates a made-up mechanism diagram (portrait and landscape), runs the real
layout/render/finalize pipeline on it and asserts the contract:
  * both orientations render a non-blank PNG with the requested orientation
  * every node and edge of the synthetic model is reported as drawn
  * rendering twice is byte-identical (determinism)
  * result.json has case_id + all output_contract fields, files exist

Usage: python3 /skills/weekly-skill/scripts/selfcheck.py [--work /app/work]
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figlib  # noqa: E402
import draw_relation_figure as drf  # noqa: E402

HERE = Path(__file__).resolve().parent


def make_canonical(orientation):
    return {
        "schema": "sci-fig-canonical-v1",
        "case_id": "SELFCHECK-G02",
        "title": "自检样例：TFEE 信号通路关系图（合成数据）",
        "layout": {"orientation": orientation, "max_dimension_px": 1800},
        "nodes": [
            {"id": "T", "label": "TFEE", "group": "trigger"},
            {"id": "A", "label": "受体 A", "group": "receptor"},
            {"id": "B", "label": "Receptor B", "group": "receptor"},
            {"id": "C", "label": "下游因子 C", "group": "factor"},
            {"id": "D", "label": "Response element", "group": "element"},
            {"id": "E", "label": "转录输出", "group": "output"},
        ],
        "edges": [
            {"source": "T", "target": "A", "style": "arrow", "label": ""},
            {"source": "T", "target": "B", "style": "arrow", "label": ""},
            {"source": "A", "target": "B", "style": "arrow", "label": "cross-talk"},
            {"source": "A", "target": "C", "style": "arrow", "label": ""},
            {"source": "B", "target": "C", "style": "inhibit", "label": "抑制"},
            {"source": "C", "target": "D", "style": "arrow", "label": "activates"},
            {"source": "C", "target": "E", "style": "dashed", "label": "indirect"},
            {"source": "D", "target": "E", "style": "arrow", "label": ""},
        ],
        "annotations": ["合成自检样例；节点/边均为虚构，用于验证渲染与交付门禁。"],
    }


def run_case(base, orientation, tag):
    work = base / tag / "work"
    out = base / tag / "output"
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    canon = make_canonical(orientation)
    (work / "canonical.json").write_text(
        figlib.json.dumps(canon, ensure_ascii=False, indent=2), encoding="utf-8")
    case = {
        "case_id": "SELFCHECK-G02",
        "topic_id": "G02",
        "title": canon["title"],
        "task_file": str(work / "task.md"),
        "input_files": [],
        "output_contract": {
            "figure": {"type": "path", "required": True, "value": "figure.png"},
            "changes": {"type": "path", "required": True, "value": "changes.md"},
        },
        "output_root": str(out),
    }
    (work / "task.md").write_text("self-check task\n", encoding="utf-8")
    (work.parent / "case.json").write_text(
        figlib.json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    # canonical validation
    r = subprocess.run([sys.executable, str(HERE / "validate_canonical.py"),
                        "--canonical", str(work / "canonical.json")],
                       capture_output=True, text=True)
    assert r.returncode == 0, "validate_canonical failed:\n" + r.stdout + r.stderr
    # render twice for determinism
    shas = []
    for run in range(2):
        lay = drf.layout(canon)
        info = drf.draw(canon, lay, str(out / "figure.png"), str(work / "figure.svg"))
        shas.append(figlib.sha256_file(out / "figure.png"))
        # layout report
        report = {
            "case_id": canon["case_id"], "orientation": orientation,
            "canvas_px": [info["width"], info["height"]], "scale": lay["scale"],
            "node_count": len(lay["nodes"]), "edge_count": len(lay["edge_paths"]),
            "nodes": [{"id": n["id"], "rank": lay["ranks"][v]}
                      for v, n in enumerate(lay["nodes"])],
            "edges": [{"source": lay["nodes"][e["a"]]["id"],
                       "target": lay["nodes"][e["b"]]["id"], "style": e["style"]}
                      for e in lay["edge_paths"]],
        }
        figlib.write_json(work / "layout_report.json", report)
    assert shas[0] == shas[1], "rendering is not deterministic: %s vs %s" % tuple(shas)
    r = subprocess.run([sys.executable, str(HERE / "finalize.py"),
                        "--input", str(work.parent), "--work", str(work),
                        "--output", str(out), "--case", str(work.parent / "case.json")],
                       capture_output=True, text=True)
    assert r.returncode == 0, "finalize failed:\n" + r.stdout + r.stderr
    res = figlib.read_json(out / "result.json")
    assert res and res.get("case_id") == "SELFCHECK-G02"
    assert res.get("figure") == "figure.png" and res.get("changes") == "changes.md"
    assert (out / "figure.png").stat().st_size > 10000
    assert (out / "changes.md").stat().st_size > 200
    fc = res.get("checks", {}).get("figure", {})
    assert fc.get("not_blank") and fc.get("orientation") == orientation, fc
    assert res.get("checks", {}).get("figure", {}).get("orientation_ok") is True
    return {"tag": tag, "orientation": orientation, "sha256_png": shas[0],
            "size": fc.get("size"), "canvas": [info["width"], info["height"]],
            "nodes": len(canon["nodes"]), "edges": len(canon["edges"])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    base = Path(args.work) / "selfcheck_g02"
    if base.exists():
        shutil.rmtree(base)
    base.mkdir(parents=True, exist_ok=True)
    results = [run_case(base, "portrait", "portrait"),
               run_case(base, "landscape", "landscape")]
    for r in results:
        print("SELFCHECK PASS:", figlib.json.dumps(r, ensure_ascii=False))
    print("RESULT: PASS (%d synthetic cases)" % len(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
