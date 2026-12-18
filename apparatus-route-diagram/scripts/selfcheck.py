#!/usr/bin/env python3
"""selfcheck.py - run the whole pipeline on the bundled SYNTHETIC examples.

Usage:
  python3 scripts/selfcheck.py [--work /tmp/apparatus_route_selfcheck] [--export-examples]

It never touches platform cases. It checks:
  * read_case -> extract_materials -> validate -> render -> finalize end to end
  * both diagram types (apparatus/landscape, route/portrait incl. feedback loop)
  * deterministic output (SVG and PNG bytes identical across two renders)
  * negative gates: bad quote, missing source, missing legend, wrong target,
    backwards route edge, cycle without a feedback edge
Exit 0 = PASS.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(HERE))
import core  # noqa: E402


def run(script, *args, cwd=None):
    cmd = [sys.executable, str(HERE / script)] + [str(a) for a in args]
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def prepare(src_case, name, work, canonical_src):
    base = Path(work) / name
    inp = base / "input"
    wdir = base / "work"
    out = base / "output"
    if base.exists():
        shutil.rmtree(base)
    core.ensure_dir(inp)
    core.ensure_dir(wdir)
    core.ensure_dir(out)
    synth = PKG / "examples" / "synthetic_case"
    case = core.read_json(synth / src_case)
    for m in case.get("materials", []):
        shutil.copyfile(synth / m, inp / m)
    shutil.copyfile(synth / "task.md", inp / "task.md")
    core.write_json(inp / "case.json", case)
    shutil.copyfile(synth / canonical_src, wdir / "canonical.json")
    return base, inp, wdir, out


def check_case(src_case, name, work, canonical_src, expected_orientation, checks):
    base, inp, wdir, out = prepare(src_case, name, work, canonical_src)
    rc, log = run("read_case.py", "--input", inp, "--work", wdir)
    checks.append(("read_case", rc == 0 and (wdir / "case_digest.json").exists()))
    rc, log = run("extract_materials.py", "--input", inp, "--work", wdir,
                  "--write-skeleton")
    ext = core.read_json(wdir / "extracted.json", {}) or {}
    cand = (ext.get("candidates") or {})
    checks.append(("extract_candidates", rc == 0 and len(cand.get("nodes") or []) > 0
                   and (wdir / "canonical.draft.json").exists()))
    rc, log = run("validate_canonical.py", "--canonical", wdir / "canonical.json",
                  "--input", inp, "--work", wdir)
    checks.append(("validate_pass", rc == 0))
    rc, log = run("render_diagram.py", "--canonical", wdir / "canonical.json",
                  "--out-svg", out / "diagram.svg", "--out-png", out / "diagram.png",
                  "--out-pdf", out / "diagram.pdf", "--report", wdir / "layout_report.json")
    checks.append(("render", rc == 0 and (out / "diagram.png").exists()
                   and (out / "diagram.svg").exists() and (out / "diagram.pdf").exists()))
    rc, log = run("finalize.py", "--input", inp, "--work", wdir, "--output", out)
    if rc != 0:
        (base / "finalize.log").write_text(log, encoding="utf-8")
        print("--- finalize failed for", name, "---")
        print(log[-2000:])
    checks.append(("finalize_pass", rc == 0))
    res = core.read_json(out / "result.json", {}) or {}
    checks.append(("result_completed", res.get("status") == "completed"
                   and res.get("case_id") == core.read_json(inp / "case.json").get("case_id")))
    checks.append(("result_contract_fields", all(
        k in res for k in ("editable_source", "export_png", "export_pdf", "record", "result"))))
    checks.append(("orientation", res.get("diagram", {}).get("orientation")
                   == expected_orientation))
    checks.append(("contract_files_exist", all(
        (out / n).exists() for n in ("diagram.svg", "diagram.png", "diagram.pdf",
                                     "changes.md", "result.json"))))

    # determinism: render twice into a temp dir
    tmp = base / "repeat"
    core.ensure_dir(tmp)
    run("render_diagram.py", "--canonical", wdir / "canonical.json",
        "--out-svg", tmp / "diagram.svg", "--out-png", tmp / "diagram.png",
        "--out-pdf", tmp / "diagram.pdf", "--report", tmp / "layout_report.json")
    checks.append(("deterministic_svg", sha(out / "diagram.svg") == sha(tmp / "diagram.svg")))
    checks.append(("deterministic_png", sha(out / "diagram.png") == sha(tmp / "diagram.png")))
    return base, inp, wdir, out, res


def check_result_contract(work, checks):
    """A contract may be a list of result.json field names (figure family shape)."""
    name = "contract_list"
    base = Path(work) / name
    inp, wdir, out = base / "input", base / "work", base / "output"
    if base.exists():
        shutil.rmtree(base)
    for d in (inp, wdir, out):
        core.ensure_dir(d)
    synth = PKG / "examples" / "synthetic_case"
    shutil.copyfile(synth / "apparatus.md", inp / "apparatus.md")
    shutil.copyfile(synth / "task.md", inp / "task.md")
    case = {"case_id": "synthetic-contract-list-01",
            "output_contract": ["case_id", "status", "editable_source", "export_artifact",
                                "content_map", "compliance_checks", "exceptions"]}
    core.write_json(inp / "case.json", case)
    canon = core.read_json(synth / "canonical_apparatus.json")
    canon["case_id"] = "synthetic-contract-list-01"
    core.write_json(wdir / "canonical.json", canon)
    run("read_case.py", "--input", inp, "--work", wdir)
    rc, log = run("validate_canonical.py", "--canonical", wdir / "canonical.json",
                  "--input", inp, "--work", wdir)
    checks.append(("contract_list:validate", rc == 0))
    rc, log = run("render_diagram.py", "--canonical", wdir / "canonical.json",
                  "--out-svg", out / "diagram.svg", "--out-png", out / "diagram.png",
                  "--out-pdf", out / "diagram.pdf", "--report", wdir / "layout_report.json")
    checks.append(("contract_list:render", rc == 0))
    rc, log = run("finalize.py", "--input", inp, "--work", wdir, "--output", out)
    if rc != 0:
        (base / "finalize.log").write_text(log, encoding="utf-8")
        print("--- finalize failed for", name, "---")
        print(log[-1500:])
    checks.append(("contract_list:finalize", rc == 0))
    res = core.read_json(out / "result.json", {}) or {}
    need = ["case_id", "status", "editable_source", "export_artifact", "content_map",
            "compliance_checks", "exceptions"]
    checks.append(("contract_list:result_fields", all(k in res for k in need)
                   and res.get("case_id") == "synthetic-contract-list-01"
                   and res.get("status") == "completed"
                   and res.get("editable_source") == "diagram.svg"
                   and res.get("export_artifact") == "diagram.png"))
    cm = res.get("content_map") or {}
    checks.append(("contract_list:content_map", len(cm.get("entities") or []) == 7
                   and len(cm.get("edges") or []) == 6
                   and all(e.get("source") for e in cm.get("entities") or [])))
    cc = res.get("compliance_checks") or {}
    checks.append(("contract_list:compliance", cc.get("svg_parses") is True
                   and cc.get("png_valid") is True and cc.get("pdf_valid") is True
                   and cc.get("validation_ok") is True))
    checks.append(("contract_list:files", (out / "content_map.json").exists()
                   and (out / "compliance_checks.json").exists()
                   and (out / "diagram.svg").exists() and (out / "diagram.png").exists()))


def mutate_and_expect_fail(base_name, name, work, canonical_src, mutator, label, checks):
    base, inp, wdir, out = prepare("case_apparatus.json" if canonical_src == "canonical_apparatus.json"
                                   else "case_route.json", name, work, canonical_src)
    canon = core.read_json(wdir / "canonical.json")
    mutator(canon)
    core.write_json(wdir / "canonical.json", canon)
    rc, log = run("validate_canonical.py", "--canonical", wdir / "canonical.json",
                  "--input", inp, "--work", wdir)
    checks.append(("negative:" + label, rc != 0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/tmp/apparatus_route_selfcheck")
    ap.add_argument("--export-examples", action="store_true")
    args = ap.parse_args()
    work = Path(args.work)
    core.ensure_dir(work)
    checks = []
    summary = {}

    for src_case, name, can, ori in (
            ("case_apparatus.json", "apparatus", "canonical_apparatus.json", "landscape"),
            ("case_route.json", "route", "canonical_route.json", "portrait")):
        base, inp, wdir, out, res = check_case(src_case, name, work, can, ori, checks)
        summary[name] = {
            "canvas": res.get("diagram", {}).get("canvas_px"),
            "nodes": res.get("diagram", {}).get("node_count"),
            "edges": res.get("diagram", {}).get("edge_count"),
            "svg_sha256": sha(out / "diagram.svg"),
            "png_sha256": sha(out / "diagram.png"),
            "pdf_sha256": sha(out / "diagram.pdf"),
        }
        if args.export_examples:
            exp = PKG / "examples" / "example_output" / name
            if exp.exists():
                shutil.rmtree(exp)
            core.ensure_dir(exp)
            for f in ("diagram.svg", "diagram.png", "diagram.pdf", "changes.md",
                      "result.json", "content_map.json", "compliance_checks.json"):
                shutil.copyfile(out / f, exp / f)
            shutil.copyfile(wdir / "canonical.json", exp / "canonical.json")
            shutil.copyfile(wdir / "validation_report.json", exp / "validation_report.json")

    check_result_contract(work, checks)

    # ------------------------------------------------------------- negative gates
    def bad_quote(c):
        c["nodes"][0]["evidence"] = "这段原文不存在于材料中"

    def missing_source(c):
        c["nodes"][0].pop("source", None)

    def empty_legend(c):
        c["legend"] = []

    def bad_target(c):
        c["edges"][0]["target"] = "nope"

    def bad_encoding(c):
        c["data_encoding"] = [{"channel": "node_size", "mapping": [{"key": "nope", "value": 1}]}]

    mutate_and_expect_fail("apparatus", "neg_quote", work, "canonical_apparatus.json",
                           bad_quote, "bad_quote", checks)
    mutate_and_expect_fail("apparatus", "neg_source", work, "canonical_apparatus.json",
                           missing_source, "missing_source", checks)
    mutate_and_expect_fail("apparatus", "neg_legend", work, "canonical_apparatus.json",
                           empty_legend, "empty_legend", checks)
    mutate_and_expect_fail("apparatus", "neg_target", work, "canonical_apparatus.json",
                           bad_target, "unknown_target", checks)
    mutate_and_expect_fail("apparatus", "neg_encoding", work, "canonical_apparatus.json",
                           bad_encoding, "unknown_encoding_key", checks)

    def backwards(c):
        c["edges"].append({"id": "e999", "source": "s4", "target": "s1", "kind": "flow",
                           "label": "错误方向", "source_ref": "route.md#L20",
                           "evidence": "阶段 1 输出样品批次表，作为阶段 2 的输入"})

    def cycle_no_feedback(c):
        for e in c["edges"]:
            if e.get("kind") == "feedback":
                e["kind"] = "flow"

    mutate_and_expect_fail("route", "neg_backward", work, "canonical_route.json",
                           backwards, "backwards_route_edge", checks)
    mutate_and_expect_fail("route", "neg_cycle", work, "canonical_route.json",
                           cycle_no_feedback, "cycle_without_feedback", checks)

    failed = [name for name, ok in checks if not ok]
    report = {"checks": [{"name": n, "ok": bool(ok)} for n, ok in checks],
              "failed": failed, "summary": summary}
    core.write_json(work / "selfcheck_report.json", report)

    print("== selfcheck ==")
    for n, ok in checks:
        print("%-28s %s" % (n, "PASS" if ok else "FAIL"))
    print("summary:", json.dumps(summary, ensure_ascii=False))
    print("wrote", work / "selfcheck_report.json")
    if args.export_examples:
        print("exported example outputs to", PKG / "examples" / "example_output")
    print("RESULT:", "PASS" if not failed else "FAIL")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
