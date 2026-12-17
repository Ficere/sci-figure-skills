#!/usr/bin/env python3
"""selfcheck.py (G04) - synthetic end-to-end validation, no external data.

Builds a made-up figure with English labels, then runs apply_text_edits +
finalize to check the output contract:
  * text is replaced at the old visual scale, long/bilingual labels wrap or
    shrink to fit, nothing is truncated
  * pixels outside the label bboxes are bit-identical, protected regions are
    untouched, image size is preserved
  * labels_check.json lists every label with old/new/lines/verified
  * result.json has case_id + all output_contract fields

Usage: python3 /skills/weekly-skill/scripts/selfcheck.py [--work /app/work]
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figlib  # noqa: E402

HERE = Path(__file__).resolve().parent


def make_image(path):
    from PIL import Image, ImageDraw, ImageFont
    fpath = figlib.find_font(cjk=True) or figlib.find_font(cjk=False)
    img = Image.new("RGB", (1400, 900), "#FFFFFF")
    d = ImageDraw.Draw(img)
    try:
        f = ImageFont.truetype(fpath, 42) if fpath else ImageFont.load_default()
        fs = ImageFont.truetype(fpath, 30) if fpath else ImageFont.load_default()
    except Exception:
        f = fs = ImageFont.load_default()
    d.rectangle([30, 30, 1370, 870], outline="#94A3B8", width=3)
    d.text((700, 90), "合成自检图：文字修正与双语排版 (self-check)", font=fs, fill="#111827",
           anchor="mm")
    d.text((300, 250), "MAPs", font=f, fill="#111827", anchor="mm")
    d.text((720, 250), "TFEE", font=f, fill="#111827", anchor="mm")
    d.text((300, 505), "Old label", font=f, fill="#111827", anchor="mm")
    d.text((760, 560), "Long English label", font=f, fill="#111827", anchor="mm")
    # protected graphic (no text)
    d.ellipse([920, 300, 1140, 480], fill="#2E86C1")
    # untouched label outside all edit boxes
    d.text((1060, 660), "Do not touch", font=fs, fill="#111827", anchor="mm")
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="PNG")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    base = Path(args.work) / "selfcheck_g04"
    if base.exists():
        shutil.rmtree(base)
    inp = base / "input"
    work = base / "work"
    out = base / "output"
    for d in (inp, work, out):
        d.mkdir(parents=True, exist_ok=True)
    make_image(inp / "original.png")
    (inp / "terms.json").write_text(json.dumps({
        "target_language": "bilingual",
        "terms": [
            {"en": "TFEE", "zh": "转录因子增强元件"},
            {"en": "Old label", "zh": "旧标签"},
            {"en": "MAPs", "zh": "MMPs（此处按任务给定词表原样替换）"},
        ],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "font_rules.json").write_text(json.dumps({
        "font_family": "sans-serif",
        "min_font_size": 10,
        "line_spacing": 1.25,
        "notes": "中英混排时中文与英文各占一行；不允许把文字删短来塞进框。",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text(
        "把 MAPs 改为 MMPs；把 TFEE 改为中英双语“转录因子增强元件 / TFEE”；"
        "把 Old label 改为“旧标签 / Old label”；把 Long English label 改为"
        "“这是一个较长的中文标签需要自动换行 / A long English label that wraps automatically”。"
        "其他文字和图形保持不变。", encoding="utf-8")
    (inp / "capability_scope.json").write_text(json.dumps({
        "allowed": ["text_replace", "bilingual_layout"],
        "must_preserve": ["graphics", "other_labels", "layout_relations"]},
        ensure_ascii=False), encoding="utf-8")
    case = {
        "case_id": "SELFCHECK-G04", "topic_id": "G04", "title": "自检样例：文字修正与双语排版",
        "task_file": str(inp / "task.md"), "input_files": [],
        "output_contract": {
            "figure": {"type": "path", "required": True, "value": "figure.png"},
            "labels_check": {"type": "path", "required": True, "value": "labels_check.json"},
        },
        "output_root": str(out),
    }
    (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
    spec = {
        "language": "bilingual",
        "items": [
            {"id": "L1", "old": "MAPs", "new": "MMPs", "bbox": [230, 215, 370, 285]},
            {"id": "L2", "old": "TFEE", "new": "转录因子增强元件\nTFEE",
             "bbox": [560, 170, 880, 330], "line_spacing": 1.25},
            {"id": "L3", "old": "Old label", "new": "旧标签\nOld label",
             "bbox": [160, 450, 440, 560], "line_spacing": 1.25},
            {"id": "L4", "old": "Long English label",
             "new": "这是一个较长的中文标签需要自动换行\nA long English label that wraps automatically",
             "bbox": [540, 480, 980, 640], "line_spacing": 1.25},
        ],
        "protect": [{"bbox": [900, 280, 1160, 500]}],
        "verified_unchanged": [{"text": "Do not touch", "language": "en",
                                "note": "未被要求修改，保持原样"}],
        "notes": "合成自检：MAPs→MMPs、TFEE→双语、长标签换行。",
    }
    (work / "text_edits.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2),
                                          encoding="utf-8")

    def run(script, extra):
        r = subprocess.run([sys.executable, str(HERE / script)] + extra,
                           capture_output=True, text=True)
        print("$", script, "->", r.returncode)
        if r.returncode != 0:
            print(r.stdout)
            print(r.stderr)
            raise SystemExit("SELFCHECK FAILED at " + script)
        return r

    run("read_case.py", ["--input", str(inp), "--work", str(work)])
    shas = []
    for _ in range(2):
        run("apply_text_edits.py", ["--base", str(inp / "original.png"),
                                    "--spec", str(work / "text_edits.json"),
                                    "--out", str(out / "figure.png"),
                                    "--report", str(work / "text_edit_report.json"),
                                    "--font-rules", str(inp / "font_rules.json"),
                                    "--input", str(inp)])
        shas.append(figlib.sha256_file(out / "figure.png"))
    assert shas[0] == shas[1], "apply_text_edits is not deterministic"
    rep = figlib.read_json(work / "text_edit_report.json")
    assert rep["outside_ops_changed_pixels"] == 0, rep
    assert rep["protected_changed_pixels"] == 0, rep
    assert rep["size_preserved"] and rep["changed_pixels"] > 0
    assert not rep["errors"], rep["errors"]
    assert all(it["fits"] for it in rep["items"]), rep["items"]
    assert all(it["rendered_text"] == it["expected_text"] for it in rep["items"])

    run("finalize.py", ["--input", str(inp), "--work", str(work), "--output", str(out),
                        "--case", str(inp / "case.json")])
    res = figlib.read_json(out / "result.json")
    lc = figlib.read_json(out / "labels_check.json")
    assert res["case_id"] == "SELFCHECK-G04" and res["status"] == "completed"
    assert res["figure"] == "figure.png" and res["labels_check"] == "labels_check.json"
    assert lc["language"] == "bilingual" and len(lc["items"]) == 4
    assert all(it["verified"] for it in lc["items"])
    assert lc["summary"]["labels_verified"] == 4
    assert lc["checks"]["outside_items_changed_pixels"] == 0
    assert lc["checks"]["protected_changed_pixels"] == 0
    assert lc["source"]["terms"]["present"] and lc["source"]["terms"]["entries"] >= 3
    print("SELFCHECK PASS:", json.dumps({
        "png_sha256": shas[0], "language": lc["language"],
        "labels": [(it["old"], it["new"], it["font_size"], it["lines"])
                   for it in lc["items"]],
        "summary": lc["summary"]}, ensure_ascii=False))
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
