#!/usr/bin/env python3
"""selfcheck.py - end-to-end check on the bundled SYNTHETIC mechanism example.

Usage: python3 scripts/selfcheck.py [--work /tmp/mechanism_selfcheck] [--export-examples]

Checks: read_case -> extract_mechanism -> validate_mechanism -> render_mechanism
-> finalize (result-field contract: case_id/status/editable_source/
export_artifact/content_map/compliance_checks/exceptions), SVG/PNG/PDF gates,
determinism, landscape orientation render, and 10 negative gates.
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


def prepare(name, work, case_src=None, canonical_src="canonical.json"):
    base = Path(work) / name
    inp, wdir, out = base / "input", base / "work", base / "output"
    if base.exists():
        shutil.rmtree(base)
    for d in (inp, wdir, out):
        core.ensure_dir(d)
    synth = PKG / "examples" / "synthetic_case"
    for f in ("paper.md", "task.md"):
        shutil.copyfile(synth / f, inp / f)
    shutil.copyfile(synth / (case_src or "case.json"), inp / "case.json")
    shutil.copyfile(synth / canonical_src, wdir / "canonical.json")
    return base, inp, wdir, out


def check_main(work, checks):
    base, inp, wdir, out = prepare("main", work)
    rc, log = run("read_case.py", "--input", inp, "--work", wdir)
    checks.append(("read_case", rc == 0 and (wdir / "case_digest.json").exists()))
    digest = core.read_json(wdir / "case_digest.json", {}) or {}
    checks.append(("result_fields_parsed", sorted(digest.get("output_contract_result_fields") or [])
                   == sorted(["case_id", "status", "editable_source", "export_artifact",
                              "content_map", "compliance_checks", "exceptions"])))
    rc, log = run("extract_mechanism.py", "--input", inp, "--work", wdir,
                  "--write-skeleton")
    ext = core.read_json(wdir / "extracted.json", {}) or {}
    cand = ext.get("candidates") or {}
    checks.append(("extract_candidates", rc == 0 and len(cand.get("entities") or []) > 0
                   and len(cand.get("interactions") or []) > 0
                   and (wdir / "canonical.draft.json").exists()))
    rc, log = run("validate_mechanism.py", "--canonical", wdir / "canonical.json",
                  "--input", inp, "--work", wdir)
    checks.append(("validate_pass", rc == 0))
    if rc != 0:
        print("--- validate failed ---")
        print(log[-1500:])
    rc, log = run("render_mechanism.py", "--canonical", wdir / "canonical.json",
                  "--out-svg", out / "diagram.svg", "--out-png", out / "diagram.png",
                  "--out-pdf", out / "diagram.pdf", "--report", wdir / "layout_report.json")
    checks.append(("render", rc == 0 and all((out / f).exists() for f in
                                             ("diagram.svg", "diagram.png", "diagram.pdf"))))
    if rc != 0:
        print("--- render failed ---")
        print(log[-1500:])
    rc, log = run("finalize.py", "--input", inp, "--work", wdir, "--output", out)
    if rc != 0:
        (base / "finalize.log").write_text(log, encoding="utf-8")
        print("--- finalize failed ---")
        print(log[-2000:])
    checks.append(("finalize_pass", rc == 0))
    res = core.read_json(out / "result.json", {}) or {}
    checks.append(("result_fields", res.get("case_id") == "SYN-MECHANISM"
                   and res.get("status") == "completed"
                   and res.get("editable_source") == "diagram.svg"
                   and res.get("export_artifact") == "diagram.png"
                   and isinstance(res.get("content_map"), dict)
                   and isinstance(res.get("compliance_checks"), dict)
                   and isinstance(res.get("exceptions"), list)))
    cm = res.get("content_map") or {}
    checks.append(("content_map", len(cm.get("entities") or []) == 12
                   and len(cm.get("interactions") or []) == 13
                   and all(e.get("source") for e in cm.get("entities") or [])
                   and all(i.get("source_ref") for i in cm.get("interactions") or [])))
    cc = res.get("compliance_checks") or {}
    checks.append(("compliance", cc.get("svg_parses") is True
                   and cc.get("png_valid") is True and cc.get("pdf_valid") is True
                   and cc.get("validation_ok") is True
                   and cc.get("membrane_spanning_entities") == ["EGFR"]
                   and cc.get("gene_entities_italic") == ["MYC"]
                   and "inferred" in (cc.get("evidence_levels") or [])))
    checks.append(("files", all((out / f).exists() for f in
                                ("content_map.json", "compliance_checks.json",
                                 "diagram.svg", "diagram.png", "diagram.pdf",
                                 "changes.md", "result.json"))))
    checks.append(("orientation", res.get("diagram", {}).get("orientation") == "portrait"))

    # determinism
    tmp = base / "repeat"
    core.ensure_dir(tmp)
    run("render_mechanism.py", "--canonical", wdir / "canonical.json",
        "--out-svg", tmp / "diagram.svg", "--out-png", tmp / "diagram.png",
        "--out-pdf", tmp / "diagram.pdf", "--report", tmp / "layout_report.json")
    checks.append(("deterministic_svg", sha(out / "diagram.svg") == sha(tmp / "diagram.svg")))
    checks.append(("deterministic_png", sha(out / "diagram.png") == sha(tmp / "diagram.png")))

    # landscape orientation render
    canon = core.read_json(wdir / "canonical.json")
    canon["layout"]["orientation"] = "landscape"
    ldir = base / "landscape"
    core.ensure_dir(ldir)
    core.write_json(ldir / "canonical.json", canon)
    rc, log = run("render_mechanism.py", "--canonical", ldir / "canonical.json",
                  "--out-svg", ldir / "diagram.svg", "--out-png", ldir / "diagram.png",
                  "--out-pdf", ldir / "diagram.pdf", "--report", ldir / "layout_report.json")
    rep = core.read_json(ldir / "layout_report.json", {}) or {}
    checks.append(("landscape_render", rc == 0 and rep.get("orientation") == "landscape"
                   and (ldir / "diagram.png").exists()))
    return base, inp, wdir, out, res


def check_negative(work, canonical_src, mutator, label, checks):
    base, inp, wdir, out = prepare("neg_" + label, work, "case.json", canonical_src)
    canon = core.read_json(wdir / "canonical.json")
    mutator(canon)
    core.write_json(wdir / "canonical.json", canon)
    rc, log = run("validate_mechanism.py", "--canonical", wdir / "canonical.json",
                  "--input", inp, "--work", wdir)
    checks.append(("negative:" + label, rc != 0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/tmp/mechanism_selfcheck")
    ap.add_argument("--export-examples", action="store_true")
    args = ap.parse_args()
    work = Path(args.work)
    core.ensure_dir(work)
    checks = []
    base, inp, wdir, out, res = check_main(work, checks)

    def bad_quote(c):
        c["entities"][0]["evidence"] = "这段原文不存在于材料中"

    def missing_source(c):
        c["entities"][0].pop("source", None)

    def label_collision(c):
        e = dict(c["entities"][0])
        e["id"] = "EGF2"
        e["label"] = "EGF"
        e["source"] = "paper.md#L4"
        e["evidence"] = "在胞外空间，配体 EGF 与细胞膜上的受体 EGFR 结合"
        c["entities"].append(e)

    def membrane_misplaced(c):
        for e in c["entities"]:
            if e["id"] == "EGFR":
                e["compartment"] = "cytoplasm"

    def bad_target(c):
        c["interactions"][0]["target"] = "nope"

    def bad_kind(c):
        c["interactions"][0]["kind"] = "binds"

    def empty_legend(c):
        c["legend"] = []

    def bad_evidence(c):
        c["interactions"][0]["evidence_level"] = "maybe"

    def bad_evidence_quote(c):
        c["interactions"][0]["evidence"] = "RAF 激活 MEK"

    def bad_encoding(c):
        c["data_encoding"] = [{"channel": "node_color",
                               "mapping": [{"key": "nope", "value": 1}]}]

    def bad_style(c):
        c["interactions"][0]["style"] = "curved"

    for fn, lab in ((bad_quote, "bad_quote"), (missing_source, "missing_source"),
                    (label_collision, "label_collision"),
                    (membrane_misplaced, "membrane_spanning_misplaced"),
                    (bad_target, "unknown_target"), (bad_kind, "unknown_kind"),
                    (empty_legend, "empty_legend"),
                    (bad_evidence, "unknown_evidence_level"),
                    (bad_evidence_quote, "wrong_evidence_quote"),
                    (bad_encoding, "unknown_encoding_key"),
                    (bad_style, "unknown_style")):
        check_negative(work, "canonical.json", fn, lab, checks)

    if args.export_examples:
        exp = PKG / "examples" / "example_output"
        if exp.exists():
            shutil.rmtree(exp)
        core.ensure_dir(exp)
        for f in ("diagram.svg", "diagram.png", "diagram.pdf", "changes.md",
                  "result.json", "content_map.json", "compliance_checks.json"):
            shutil.copyfile(out / f, exp / f)
        shutil.copyfile(wdir / "canonical.json", exp / "canonical.json")
        shutil.copyfile(wdir / "validation_report.json", exp / "validation_report.json")

    failed = [n for n, ok in checks if not ok]
    summary = {"canvas": res.get("diagram", {}).get("canvas_px"),
               "png_px": res.get("diagram", {}).get("png_px"),
               "entities": res.get("diagram", {}).get("entity_count"),
               "interactions": res.get("diagram", {}).get("interaction_count"),
               "svg_sha256": sha(out / "diagram.svg"),
               "png_sha256": sha(out / "diagram.png")}
    core.write_json(work / "selfcheck_report.json",
                    {"checks": [{"name": n, "ok": bool(ok)} for n, ok in checks],
                     "failed": failed, "summary": summary})
    print("== selfcheck ==")
    for n, ok in checks:
        print("%-32s %s" % (n, "PASS" if ok else "FAIL"))
    print("summary:", json.dumps(summary, ensure_ascii=False))
    print("wrote", work / "selfcheck_report.json")
    if args.export_examples:
        print("exported example outputs to", PKG / "examples" / "example_output")
    print("RESULT:", "PASS" if not failed else "FAIL")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
