#!/usr/bin/env python3
"""selfcheck.py — end-to-end local test on a synthetic (self-made) case.

Runs the whole pipeline (probe -> read_case -> extract_candidates ->
validate -> render -> finalize) on synthetic materials that are NOT any
official evaluation case, then exercises negative paths, determinism, a data
update re-draw and a portrait variant.  Exits non-zero if any check fails.

Usage:
  python3 selfcheck.py --work /app/work/_selfcheck
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE if (HERE / "render_diagram.py").exists() else HERE / "scripts"
EXAMPLES = HERE.parent / "examples"

MECH = """# Source passage (synthetic self-check material)

IL-6 binds IL-6R on the surface of CD8+ T cells.
IL-6 activates STAT3 in CD8+ T cells.
SOCS3 inhibits STAT3 in CD8+ T cells.
STAT3 promotes PD-1 expression in tumor-infiltrating T cells.
STAT3 leads to exhaustion of CD8+ T cells.
"""
CSV = """condition,Control,Control_sd,Anti_IL6,Anti_IL6_sd,Anti_PD1,Anti_PD1_sd
Naive CD8+,42.1,3.2,44.5,2.9,41.8,3.5
Tumor-infiltrating CD8+,18.3,2.1,39.6,3.8,35.2,4.1
Exhausted CD8+,9.4,1.5,24.8,2.7,31.0,3.3
"""

CASE = {
    "case_id": "SELFCHECK-DIAGRAM-01",
    "task_instruction": "Synthetic self-check case: editable relationship schematic + bar chart.",
    "output_contract": {
        "case_id": "keep",
        "editable_source": "editable layered SVG",
        "exports": "PNG and PDF",
        "legend": "legend/data mapping",
        "provenance": "element-to-source mapping",
        "change_log": "changes and open items",
    },
}


def mk_canonical(chart=True):
    canon = {
        "schema_version": "1.0",
        "figure_id": "selfcheck-figure",
        "title": "Selfcheck: IL-6/STAT3 axis in CD8+ T cells",
        "layout": {"orientation": "landscape", "width": 2000, "direction": "LR"},
        "entities": [
            {"id": "e_il6", "label": "IL-6", "sublabel": "cytokine", "kind": "protein",
             "compartment": "extracellular", "layer": 0, "group": "g1",
             "source": {"file": "materials/mechanism.md", "quote": "IL-6 activates STAT3 in CD8+ T cells."}},
            {"id": "e_il6r", "label": "IL-6R", "sublabel": "receptor", "kind": "protein",
             "compartment": "membrane", "layer": 1, "group": "g1",
             "source": {"file": "materials/mechanism.md", "quote": "IL-6 binds IL-6R on the surface of CD8+ T cells."}},
            {"id": "e_socs3", "label": "SOCS3", "sublabel": "feedback inhibitor", "kind": "protein",
             "compartment": "cytoplasm", "layer": 1, "order": 1, "group": "g1",
             "source": {"file": "materials/mechanism.md", "quote": "SOCS3 inhibits STAT3 in CD8+ T cells."}},
            {"id": "e_stat3", "label": "STAT3", "sublabel": "transcription factor", "kind": "protein",
             "compartment": "cytoplasm", "layer": 2, "group": "g1",
             "source": {"file": "materials/mechanism.md", "quote": "IL-6 activates STAT3 in CD8+ T cells."}},
            {"id": "e_pd1", "label": "PD-1", "sublabel": "inhibitory receptor", "kind": "protein",
             "compartment": "membrane", "layer": 3, "group": "g2",
             "source": {"file": "materials/mechanism.md", "quote": "STAT3 promotes PD-1 expression in tumor-infiltrating T cells."}},
            {"id": "e_exhaust", "label": "CD8+ T-cell exhaustion", "sublabel": "state", "kind": "process",
             "compartment": "outcome", "layer": 4, "group": "g2",
             "source": {"file": "materials/mechanism.md", "quote": "STAT3 leads to exhaustion of CD8+ T cells."}},
        ],
        "relations": [
            {"id": "r1", "from": "e_il6", "to": "e_il6r", "type": "binds", "label": "binds",
             "source": {"file": "materials/mechanism.md", "quote": "IL-6 binds IL-6R on the surface of CD8+ T cells."}},
            {"id": "r2", "from": "e_il6", "to": "e_stat3", "type": "activates", "label": "activates",
             "source": {"file": "materials/mechanism.md", "quote": "IL-6 activates STAT3 in CD8+ T cells."}},
            {"id": "r3", "from": "e_socs3", "to": "e_stat3", "type": "inhibits", "label": "inhibits",
             "source": {"file": "materials/mechanism.md", "quote": "SOCS3 inhibits STAT3 in CD8+ T cells."}},
            {"id": "r4", "from": "e_stat3", "to": "e_pd1", "type": "activates", "label": "promotes",
             "source": {"file": "materials/mechanism.md", "quote": "STAT3 promotes PD-1 expression in tumor-infiltrating T cells."}},
            {"id": "r5", "from": "e_stat3", "to": "e_exhaust", "type": "leads_to", "label": "leads to",
             "source": {"file": "materials/mechanism.md", "quote": "STAT3 leads to exhaustion of CD8+ T cells."}},
        ],
        "groups": [
            {"id": "g1", "label": "signaling", "members": ["e_il6", "e_il6r", "e_socs3", "e_stat3"], "color": "#1f77b4",
             "source": {"file": "materials/mechanism.md", "quote": "IL-6 activates STAT3 in CD8+ T cells."}},
            {"id": "g2", "label": "outcome", "members": ["e_pd1", "e_exhaust"], "color": "#d62728",
             "source": {"file": "materials/mechanism.md", "quote": "STAT3 leads to exhaustion of CD8+ T cells."}},
        ],
        "legend": [
            {"label": "Binding", "type": "binds"},
            {"label": "Activation", "type": "activates"},
            {"label": "Inhibition", "type": "inhibits"},
            {"label": "Leads to", "type": "leads_to"},
        ],
        "charts": [],
        "notes": ["Synthetic self-check figure; not an evaluation case."],
    }
    if chart:
        canon["charts"] = [{
            "id": "chart_pd1", "panel": "B", "chart_type": "grouped_bar",
            "title": "PD-1+ fraction by CD8+ T-cell state",
            "x": "condition", "x_label": "CD8+ T-cell state", "y_label": "PD-1+ cells", "y_unit": "%",
            "data_file": "materials/expression.csv",
            "series": [
                {"column": "Control", "label": "Control", "color": "#4c78a8", "error_column": "Control_sd"},
                {"column": "Anti_IL6", "label": "Anti-IL-6", "color": "#f58518", "error_column": "Anti_IL6_sd"},
                {"column": "Anti_PD1", "label": "Anti-PD-1", "color": "#54a24b", "error_column": "Anti_PD1_sd"},
            ],
            "source": {"file": "materials/expression.csv", "quote": "Naive CD8+,42.1,3.2,44.5,2.9,41.8,3.5"},
        }]
    return canon


class Checker:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.lines = []

    def check(self, name, cond, detail=""):
        ok = bool(cond)
        self.passed += 1 if ok else 0
        self.failed += 0 if ok else 1
        mark = "ok  " if ok else "FAIL"
        self.lines.append(f"[{mark}] {name}" + (f" — {detail}" if detail else ""))
        print(self.lines[-1], flush=True)
        return ok


def run(script, args, env, cwd=None):
    cmd = [sys.executable, str(SCRIPTS / script)] + args
    p = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=cwd)
    return p.returncode, p.stdout, p.stderr


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=None)
    args = ap.parse_args()
    if args.work:
        work = Path(args.work)
    elif Path("/app").exists() and os.access("/app", os.W_OK):
        work = Path("/app/work/_selfcheck")
    else:
        work = Path.cwd() / "work" / "selfcheck"
    if work.exists():
        shutil.rmtree(work)
    inp = work / "input"
    (inp / "materials").mkdir(parents=True, exist_ok=True)
    (inp / "materials" / "mechanism.md").write_text(MECH, encoding="utf-8")
    (inp / "materials" / "expression.csv").write_text(CSV, encoding="utf-8")
    (inp / "case.json").write_text(json.dumps(CASE, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("# Synthetic self-check task\nEditable relationship schematic + bar chart.\n",
                                 encoding="utf-8")
    wdir = work / "w"
    wdir.mkdir(parents=True, exist_ok=True)
    out = work / "out"
    out.mkdir(exist_ok=True)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    C = Checker()

    rc, so, se = run("probe_env.py", ["--work", str(wdir)], env)
    C.check("probe_env", rc == 0 and (wdir / "env_report.json").exists(),
            f"rc={rc} {se.strip()[:120]}")
    env_report = json.loads((wdir / "env_report.json").read_text()) if (wdir / "env_report.json").exists() else {}
    has_pil = bool((env_report.get("fonts") or {}).get("has_pillow"))
    if not has_pil:
        print("NOTE: Pillow not available in this Python — PNG/PDF checks will be skipped/shrunk.")

    rc, so, se = run("read_case.py", ["--input", str(inp), "--work", str(wdir)], env)
    inv = json.loads((wdir / "case_inventory.json").read_text()) if (wdir / "case_inventory.json").exists() else {}
    C.check("read_case inventory", rc == 0 and inv.get("case_id") == "SELFCHECK-DIAGRAM-01"
            and set(CASE["output_contract"]) <= set(inv.get("output_contract_keys", [])),
            f"rc={rc} keys={inv.get('output_contract_keys')}")

    rc, so, se = run("extract_candidates.py", ["--input", str(inp), "--work", str(wdir)], env)
    ext = json.loads((wdir / "extracted_candidates.json").read_text()) if (wdir / "extracted_candidates.json").exists() else {}
    C.check("extract_candidates relations", rc == 0 and len(ext.get("relation_candidates", [])) >= 4,
            f"rc={rc} rels={len(ext.get('relation_candidates', []))}")
    C.check("extract_candidates table", any(t.get("file") == "materials/expression.csv" and t.get("rows") == 3
                                            for t in ext.get("tables", [])),
            f"tables={[t.get('file') for t in ext.get('tables', [])]}")

    canon_path = work / "canonical.json"
    canon_path.write_text(json.dumps(mk_canonical(), ensure_ascii=False, indent=2), encoding="utf-8")
    rc, so, se = run("validate_canonical.py", ["--canonical", str(canon_path), "--input", str(inp),
                                               "--out", str(wdir / "validation.json")], env)
    val = json.loads((wdir / "validation.json").read_text()) if (wdir / "validation.json").exists() else {}
    C.check("validate canonical passes", rc == 0 and "RESULT: PASS" in so,
            f"rc={rc} counts={val.get('counts')}")
    C.check("provenance verified for all elements", val.get("counts", {}).get("verified_sources", 0) >= 13
            and not val.get("warnings"), f"counts={val.get('counts')} warnings={len(val.get('warnings', []))}")

    rc, so, se = run("render_diagram.py", ["--canonical", str(canon_path), "--input", str(inp),
                                           "--outdir", str(out), "--work", str(wdir), "--prefix", "figure",
                                           "--formats", "svg,png,pdf"], env)
    C.check("render svg+png+pdf", rc == 0 and (out / "figure.svg").exists()
            and (out / "figure.png").exists() and (out / "figure.pdf").exists(),
            f"rc={rc} {se.strip()[:200]}")
    svg = (out / "figure.svg").read_text(encoding="utf-8") if (out / "figure.svg").exists() else ""
    C.check("svg editable text + entity groups", svg.count("<text ") >= 12
            and 'data-role="entity-label:e_il6"' in svg and 'id="node-e_il6"' in svg
            and "<image" not in svg and 'data-layer="relations"' in svg,
            f"texts={svg.count('<text ')}")
    if has_pil:
        from PIL import Image
        im = Image.open(out / "figure.png")
        C.check("png landscape canvas", im.width > im.height and im.height >= 600,
                f"size={im.size}")
        with open(out / "figure.pdf", "rb") as f:
            pdf_head = f.read(8)
        C.check("pdf header", pdf_head.startswith(b"%PDF"), f"head={pdf_head!r}")

    rc, so, se = run("finalize.py", ["--canonical", str(canon_path), "--outdir", str(out),
                                     "--work", str(wdir), "--input", str(inp), "--prefix", "figure"], env)
    C.check("finalize PASS", rc == 0 and "FINALIZE PASS" in so, f"rc={rc} {se.strip()[:120]}")
    res = json.loads((out / "result.json").read_text()) if (out / "result.json").exists() else {}
    C.check("result.json contract fields", res.get("case_id") == "SELFCHECK-DIAGRAM-01"
            and all(k in res for k in CASE["output_contract"]),
            f"keys={sorted(res.keys())[:14]}")
    C.check("result gate + mapping", (res.get("checks") or {}).get("gate") == "PASS"
            and res.get("editable_source") == "figure.svg"
            and all(x in str(res.get("exports")) for x in ("figure.png", "figure.pdf")),
            f"editable_source={res.get('editable_source')} exports={res.get('exports')}")
    prov = json.loads((out / "provenance.json").read_text()) if (out / "provenance.json").exists() else {}
    C.check("provenance.json per-element", len(prov.get("elements", [])) >= 13
            and all(el.get("verification", {}).get("status") in ("verified", "note_only")
                    for el in prov.get("elements", []) if el.get("kind") in ("entity", "relation")),
            f"elements={len(prov.get('elements', []))}")

    # determinism
    out2 = work / "out2"
    out2.mkdir(exist_ok=True)
    rc, so, se = run("render_diagram.py", ["--canonical", str(canon_path), "--input", str(inp),
                                           "--outdir", str(out2), "--work", str(wdir), "--prefix", "figure",
                                           "--formats", "svg,png,pdf"], env)
    same_svg = (out2 / "figure.svg").exists() and sha(out / "figure.svg") == sha(out2 / "figure.svg")
    same_png = (out2 / "figure.png").exists() and sha(out / "figure.png") == sha(out2 / "figure.png")
    C.check("deterministic svg+png", rc == 0 and same_svg and same_png,
            f"svg_same={same_svg} png_same={same_png}")

    # data update -> redraw (legend mapping stable, image changes)
    inp_mut = work / "input_mut"
    shutil.copytree(inp, inp_mut)
    csv_mut = (inp_mut / "materials" / "expression.csv").read_text()
    lines = csv_mut.splitlines()
    new_lines = [lines[0]]
    for ln in lines[1:]:
        parts = ln.split(",")
        for i in range(1, len(parts)):
            try:
                parts[i] = f"{float(parts[i]) * 2:.1f}"
            except ValueError:
                pass
        new_lines.append(",".join(parts))
    (inp_mut / "materials" / "expression.csv").write_text("\n".join(new_lines) + "\n")
    out_mut = work / "out_mut"
    out_mut.mkdir(exist_ok=True)
    rc, so, se = run("render_diagram.py", ["--canonical", str(canon_path), "--input", str(inp_mut),
                                           "--outdir", str(out_mut), "--work", str(wdir), "--prefix", "figure",
                                           "--formats", "svg,png,pdf"], env)
    lr_orig = json.loads((out / "layout_report.json").read_text()) if (out / "layout_report.json").exists() else {}
    lr_mut = json.loads((out_mut / "layout_report.json").read_text()) if (out_mut / "layout_report.json").exists() else {}
    orig_chart = (lr_orig.get("layout", {}).get("charts") or [{}])[0]
    mut_chart = (lr_mut.get("layout", {}).get("charts") or [{}])[0]
    svg_mut = (out_mut / "figure.svg").read_text() if (out_mut / "figure.svg").exists() else ""
    C.check("data update redraws chart, keeps legend mapping",
            rc == 0 and orig_chart.get("values") != mut_chart.get("values")
            and [s.get("color") for s in orig_chart.get("series", [])] == [s.get("color") for s in mut_chart.get("series", [])]
            and all(s.get("label") in svg_mut for s in orig_chart.get("series", [])),
            f"orig={orig_chart.get('values')} mut={mut_chart.get('values')}")

    # negative: wrong quote
    bad = mk_canonical()
    bad["entities"][0]["source"]["quote"] = "IL-6 inhibits STAT3 in CD8+ T cells."
    bad_path = work / "canonical_bad_quote.json"
    bad_path.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    rc, so, se = run("validate_canonical.py", ["--canonical", str(bad_path), "--input", str(inp),
                                               "--out", str(wdir / "validation_bad_quote.json")], env)
    vb = json.loads((wdir / "validation_bad_quote.json").read_text()) if (wdir / "validation_bad_quote.json").exists() else {}
    C.check("negative: wrong quote rejected", rc != 0 and any(e["code"] == "E_PROVENANCE_QUOTE" for e in vb.get("errors", [])),
            f"rc={rc} codes={[e['code'] for e in vb.get('errors', [])]}")

    # negative: relation endpoint
    bad2 = mk_canonical()
    bad2["relations"][0]["to"] = "e_missing"
    bad2_path = work / "canonical_bad_endpoint.json"
    bad2_path.write_text(json.dumps(bad2, ensure_ascii=False), encoding="utf-8")
    rc, so, se = run("validate_canonical.py", ["--canonical", str(bad2_path), "--input", str(inp)], env)
    C.check("negative: unknown relation endpoint rejected", rc != 0 and "E_REL_NODE" in so, f"rc={rc}")

    # negative: missing source object
    bad3 = mk_canonical()
    bad3["entities"][1].pop("source")
    bad3_path = work / "canonical_bad_source.json"
    bad3_path.write_text(json.dumps(bad3, ensure_ascii=False), encoding="utf-8")
    rc, so, se = run("validate_canonical.py", ["--canonical", str(bad3_path), "--input", str(inp)], env)
    C.check("negative: unsourced entity rejected", rc != 0 and "E_PROVENANCE_MISSING" in so, f"rc={rc}")

    # negative: chart column missing
    bad4 = mk_canonical()
    bad4["charts"][0]["series"][0]["column"] = "NotAColumn"
    bad4_path = work / "canonical_bad_chart.json"
    bad4_path.write_text(json.dumps(bad4, ensure_ascii=False), encoding="utf-8")
    rc, so, se = run("validate_canonical.py", ["--canonical", str(bad4_path), "--input", str(inp)], env)
    C.check("negative: chart column missing rejected", rc != 0 and "E_CHART_SERIES" in so, f"rc={rc}")

    # negative: finalize with missing PNG
    out_bad = work / "out_missing_png"
    if out_bad.exists():
        shutil.rmtree(out_bad)
    shutil.copytree(out, out_bad)
    (out_bad / "figure.png").unlink()
    rc, so, se = run("finalize.py", ["--canonical", str(canon_path), "--outdir", str(out_bad),
                                     "--work", str(wdir), "--input", str(inp), "--prefix", "figure"], env)
    C.check("negative: finalize rejects missing PNG", rc != 0 and "FINALIZE FAIL" in so and "E_GATE_MISSING" in so,
            f"rc={rc}")

    # portrait variant (schematic only, TB)
    port = mk_canonical(chart=False)
    port["layout"] = {"orientation": "portrait", "width": 1200, "direction": "TB"}
    port_path = work / "canonical_portrait.json"
    port_path.write_text(json.dumps(port, ensure_ascii=False), encoding="utf-8")
    out_p = work / "out_portrait"
    out_p.mkdir(exist_ok=True)
    rc, so, se = run("render_diagram.py", ["--canonical", str(port_path), "--input", str(inp),
                                           "--outdir", str(out_p), "--work", str(wdir), "--prefix", "figure",
                                           "--formats", "svg,png,pdf"], env)
    rc2, so2, se2 = run("finalize.py", ["--canonical", str(port_path), "--outdir", str(out_p),
                                        "--work", str(wdir), "--input", str(inp), "--prefix", "figure"], env)
    ok_p = rc == 0 and rc2 == 0 and "FINALIZE PASS" in so2
    if has_pil and (out_p / "figure.png").exists():
        from PIL import Image
        im = Image.open(out_p / "figure.png")
        ok_p = ok_p and im.height > im.width
    C.check("portrait variant passes gate and is taller than wide", ok_p, f"rc={rc}/{rc2}")

    # chart-only variant
    chart_only = mk_canonical(chart=True)
    chart_only["entities"] = []
    chart_only["relations"] = []
    chart_only["groups"] = []
    chart_only["legend"] = []
    chart_only["layout"] = {"orientation": "landscape", "width": 1600}
    co_path = work / "canonical_chart_only.json"
    co_path.write_text(json.dumps(chart_only, ensure_ascii=False), encoding="utf-8")
    out_c = work / "out_chart_only"
    out_c.mkdir(exist_ok=True)
    rc, so, se = run("validate_canonical.py", ["--canonical", str(co_path), "--input", str(inp)], env)
    rc_r, so_r, se_r = run("render_diagram.py", ["--canonical", str(co_path), "--input", str(inp),
                                                 "--outdir", str(out_c), "--work", str(wdir), "--prefix", "figure",
                                                 "--formats", "svg,png,pdf"], env)
    rc_f, so_f, se_f = run("finalize.py", ["--canonical", str(co_path), "--outdir", str(out_c),
                                           "--work", str(wdir), "--input", str(inp), "--prefix", "figure"], env)
    C.check("chart-only variant passes", rc == 0 and rc_r == 0 and rc_f == 0 and "FINALIZE PASS" in so_f,
            f"rc={rc}/{rc_r}/{rc_f} {se_f.strip()[:120]}")

    total = C.passed + C.failed
    print(f"\nRESULT: {'PASS' if C.failed == 0 else 'FAIL'} ({C.passed}/{total} checks)")
    if C.failed:
        print("failed checks:")
        for l in C.lines:
            if "FAIL" in l:
                print(" ", l)
    return 0 if C.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
