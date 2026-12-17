#!/usr/bin/env python3
"""selfcheck.py (G03) - synthetic end-to-end validation, no external data.

Builds a made-up "before" figure plus a decoy "current" version, then runs:
  resolve_versions -> apply_local_edit (recolor + text + protect) -> make_before_after
  -> finalize
and asserts the invariants: version resolution picks the historical base, pixels
outside the edit regions are bit-identical, protected pixels are untouched,
result.json satisfies the output contract.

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


def make_image(path, decoy=False):
    from PIL import Image, ImageDraw, ImageFont
    fpath = figlib.find_font(cjk=True) or figlib.find_font(cjk=False)
    img = Image.new("RGB", (1400, 900), "#FFFFFF")
    d = ImageDraw.Draw(img)
    try:
        f = ImageFont.truetype(fpath, 40) if fpath else ImageFont.load_default()
        f2 = ImageFont.truetype(fpath, 30) if fpath else ImageFont.load_default()
    except Exception:
        f = f2 = ImageFont.load_default()
    d.rectangle([40, 40, 1360, 860], outline="#94A3B8", width=3)
    d.text((700, 100), "合成自检图：局部图例替换 (self-check)", font=f, fill="#111827", anchor="mm")
    # target swatch (to recolor)
    d.rounded_rectangle([150, 220, 450, 420], radius=24, fill="#D9534F", outline="#7F1D1D", width=4)
    d.text((300, 500), "旧图例 / Old", font=f2, fill="#111827", anchor="mm")
    # text target
    d.text((700, 650), "MAPs", font=f, fill="#111827", anchor="mm")
    # protected element (must not change)
    d.ellipse([900, 220, 1200, 420], fill="#2E86C1")
    d.text((1050, 500), "protected", font=f2, fill="#111827", anchor="mm")
    if decoy:
        d.rectangle([0, 0, 200, 200], fill="#333333")  # unrelated current version
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="PNG")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    base = Path(args.work) / "selfcheck_g03"
    if base.exists():
        shutil.rmtree(base)
    inp = base / "input"
    work = base / "work"
    out = base / "output"
    for d in (inp, work, out):
        d.mkdir(parents=True, exist_ok=True)
    make_image(inp / "reference.png", decoy=False)
    make_image(inp / "current.png", decoy=True)
    (inp / "versions.json").write_text(json.dumps({
        "versions": [
            {"version": "v1", "file": "reference.png", "note": "历史版本（本轮底图）"},
            {"version": "v2", "file": "current.png", "note": "当前版本"},
        ],
        "base_for_this_round": "v1",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text(
        "本轮基于历史版本 v1（reference.png）替换图例：把红色图例块改为蓝色，"
        "并把文字 MAPs 改为 MMPs；其余部分保持不变。", encoding="utf-8")
    (inp / "capability_scope.json").write_text(json.dumps({
        "allowed": ["recolor", "text"], "must_preserve": ["protected"],
        "base_version": "v1"}, ensure_ascii=False), encoding="utf-8")
    case = {
        "case_id": "SELFCHECK-G03", "topic_id": "G03", "title": "自检样例：局部图例替换",
        "task_file": str(inp / "task.md"),
        "input_files": [],
        "output_contract": {
            "figure": {"type": "path", "required": True, "value": "figure.png"},
            "comparison": {"type": "path", "required": True, "value": "before_after.png"},
            "changes": {"type": "path", "required": True, "value": "changes.md"},
        },
        "output_root": str(out),
    }
    (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2),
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
    run("resolve_versions.py", ["--input", str(inp), "--work", str(work)])
    vr = figlib.read_json(work / "versions_report.json")
    assert vr["base"]["file"] == "reference.png", vr["base"]

    spec = {
        "ops": [
            {"type": "recolor", "bbox": [140, 210, 460, 430], "mode": "not_background",
             "new_color": "#2E86C1", "tolerance": 40, "preserve_shading": True},
            {"type": "text", "bbox": [560, 600, 840, 700], "text": "MMPs",
             "align": "center"},
            {"type": "text", "bbox": [180, 460, 420, 540], "text": "新图例 / New",
             "align": "center"},
        ],
        "protect": [{"bbox": [880, 200, 1220, 440]}],
    }
    (work / "edit_spec.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    shas = []
    for _ in range(2):
        run("apply_local_edit.py", ["--base", str(inp / "reference.png"),
                                    "--spec", str(work / "edit_spec.json"),
                                    "--out", str(out / "figure.png"),
                                    "--report", str(work / "edit_report.json"),
                                    "--work", str(work), "--input", str(inp)])
        shas.append(figlib.sha256_file(out / "figure.png"))
    assert shas[0] == shas[1], "apply_local_edit not deterministic"
    er = figlib.read_json(work / "edit_report.json")
    assert er["outside_ops_changed_pixels"] == 0, er
    assert er["protected_changed_pixels"] == 0, er
    assert er["changed_pixels"] > 0 and er["size_preserved"]
    run("make_before_after.py", ["--before", str(inp / "reference.png"),
                                 "--after", str(out / "figure.png"),
                                 "--out", str(out / "before_after.png"),
                                 "--caption", "自检样例：左为底图，右为局部修改结果",
                                 "--report", str(work / "comparison_report.json")])
    run("finalize.py", ["--input", str(inp), "--work", str(work), "--output", str(out),
                        "--case", str(inp / "case.json")])
    res = figlib.read_json(out / "result.json")
    assert res["case_id"] == "SELFCHECK-G03"
    for f, v in (("figure", "figure.png"), ("comparison", "before_after.png"),
                 ("changes", "changes.md")):
        assert res.get(f) == v and (out / v).stat().st_size > 0
    assert res["checks"]["edit"]["outside_ops_changed_pixels"] == 0
    assert res["status"] == "completed"
    print("SELFCHECK PASS:", json.dumps({
        "base": vr["base"]["file"], "changed_pixels": er["changed_pixels"],
        "changed_fraction": er["changed_fraction"], "png_sha256": shas[0],
        "outputs": sorted(p.name for p in out.iterdir())}, ensure_ascii=False))
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
