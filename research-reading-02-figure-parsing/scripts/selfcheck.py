#!/usr/bin/env python3
"""End-to-end self-check for research-figure-reading on a SYNTHETIC case.

Generates a small synthetic PNG line chart (in --work, never in outputs), a
material.json with literal tables, runs the full pipeline with a synthetic
reading.json, then runs negative mutations against the validator.

Usage: python3 selfcheck.py --work /path/to/work [--publish-example]
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from calibrate import to_pixel, to_value  # noqa: E402
from imgio import read_image, read_png_stdlib, write_png  # noqa: E402
from srclib import jload, sha256_file  # noqa: E402
from validate_result import validate_result  # noqa: E402

EXAMPLES = HERE.parent / "examples" / "synthetic_case"
CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f" :: {detail}" if detail and not cond else ""))


def run(cmd, expect=0):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable] + cmd, env=env, capture_output=True, text=True)
    if expect is not None and r.returncode != expect:
        print("STDOUT", r.stdout[-2000:])
        print("STDERR", r.stderr[-2000:])
        raise RuntimeError(f"command failed: {cmd} rc={r.returncode}")
    return r


def make_line_png(path: Path):
    w, h = 320, 240
    white = (255, 255, 255)
    black = (0, 0, 0)
    blue = (30, 90, 200)
    rows = [[white for _ in range(w)] for _ in range(h)]

    def setpx(x, y, c):
        if 0 <= x < w and 0 <= y < h:
            rows[y][x] = c

    # axes
    for x in range(40, 301):
        setpx(x, 200, black); setpx(x, 201, black)
    for y in range(20, 201):
        setpx(40, y, black); setpx(41, y, black)
    # ticks: x 0..10 at 26 px/unit, y 0..10 at 18 px/unit
    for i in range(11):
        tx = 40 + 26 * i
        for dy in range(0, 5):
            setpx(tx, 200 - dy, black)
    for j in range(11):
        ty = 200 - 18 * j
        for dx in range(0, 5):
            setpx(40 + dx, ty, black)
    # line: (x=0,y=0) at pixel (40,200) -> (x=10,y=10) at pixel (300,20)
    for px in range(40, 301):
        py = 200 - (px - 40) * 180.0 / 260.0
        for d in (-1, 0, 1):
            setpx(px, int(round(py)) + d, blue)
    write_png(path, w, h, rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="work")
    ap.add_argument("--publish-example", action="store_true")
    a = ap.parse_args()
    root = Path(__file__).resolve().parent.parent
    work_root = Path(a.work).resolve()
    sc = work_root / "selfcheck"
    if sc.exists():
        shutil.rmtree(sc)
    inp, wk, out = sc / "input", sc / "work", sc / "out"
    (inp / "artifacts").mkdir(parents=True)

    # synthetic inputs
    png = inp / "artifacts" / "SYN-fig1.png"
    make_line_png(png)
    sha = sha256_file(png)
    tmpl = (EXAMPLES / "case.template.json").read_text(encoding="utf-8").replace("__SHA__", sha)
    (inp / "case.json").write_text(tmpl, encoding="utf-8")
    shutil.copy2(EXAMPLES / "material.json", inp / "material.json")
    shutil.copy2(EXAMPLES / "task.md", inp / "task.md")

    # 1. probe / discover
    run([str(HERE / "probe_env.py"), "--work", str(wk)])
    check("probe writes environment.json", (wk / "environment.json").exists())
    r = run([str(HERE / "discover_input.py"), "--input", str(inp), "--work", str(wk)])
    check("discover prints CASE_ID SYN-C01", "CASE_ID SYN-C01" in r.stdout)
    inv = jload(wk / "inventory.json")
    check("required image sha verified", inv["scope"]["required_images"][0]["ok"] is True)
    check("required table ids discovered", inv["scope"]["required_table_ids"] == ["SYN-P001", "SYN-P002"])
    check("status enum parsed", inv["contract_status_enum"][0] == "answered")

    # 2. tables
    r = run([str(HERE / "tables.py"), "--input", str(inp), "--work", str(wk)])
    tabs = jload(wk / "tables.json")
    check("both tables found", all(t["found"] for t in tabs["tables"]))
    check("table rows literal", tabs["tables"][0]["rows"][0] == ["PLA", "45.2", "3.1"])

    # 3. image tools + PNG decode + calibration
    w, h, rows, info = read_image(png)
    check("image decoded stdlib", (w, h) == (320, 240) and info["format"] == "png")
    w2, h2, rows2 = read_png_stdlib(png)
    check("stdlib PNG decode agrees", (w2, h2) == (320, 240) and rows2[0][0] == (255, 255, 255))
    r = run([str(HERE / "figure_tools.py"), "inspect", "--img", str(png)])
    check("inspect reports size", "width: 320" in r.stdout and "height: 240" in r.stdout)
    r = run([str(HERE / "figure_tools.py"), "column", "--img", str(png), "--x", "170", "--threshold", "150"])
    check("column scan finds the curve near y=110", "y=10" in r.stdout or "y=11" in r.stdout, r.stdout)
    crop = wk / "crop.png"
    r = run([str(HERE / "figure_tools.py"), "crop", "--img", str(png), "--box", "40,20,300,200",
             "--scale", "2", "--out", str(crop)])
    check("crop written under work", crop.exists() and crop.stat().st_size > 100)
    r = run([str(HERE / "figure_tools.py"), "probe", "--img", str(png), "--at", "170,100"])
    check("probe prints rgb/luminance", "rgb=" in r.stdout and "luminance=" in r.stdout)
    r = run([str(HERE / "figure_tools.py"), "stats", "--img", str(png)])
    check("stats prints background/size", "background_estimate_rgb" in r.stdout and "size: 320x240" in r.stdout)
    r = run([str(HERE / "calibrate.py"), "--axis", "x", "--scale", "linear",
             "--p1", "40", "--v1", "0", "--p2", "300", "--v2", "10", "--pixel", "170"])
    check("linear calibration 170px -> 5", "value=5" in r.stdout, r.stdout)
    r = run([str(HERE / "calibrate.py"), "--axis", "y", "--scale", "log",
             "--p1", "100", "--v1", "1", "--p2", "300", "--v2", "100", "--pixel", "200"])
    check("log calibration 200px -> 10", "value=10" in r.stdout, r.stdout)
    check("inverse calibration round-trips", abs(to_pixel(to_value(170, {"scale": "linear", "p1": 40, "v1": 0, "p2": 300, "v2": 10}),
                                                       {"scale": "linear", "p1": 40, "v1": 0, "p2": 300, "v2": 10}) - 170) < 1e-9)

    # 4. synthetic reading.json
    t1 = tabs["tables"][0]
    t2 = tabs["tables"][1]
    reading = {
        "case_id": "SYN-C01",
        "status": "answered",
        "figures": [{
            "source_id": "artifacts/SYN-fig1.png",
            "sha256": sha,
            "figure_label": "Figure 1 (synthetic stress-strain plot)",
            "kind": "line_plot",
            "quantitative": True,
            "confidence": "medium",
            "axes": [
                {"name": "x", "label": "Strain (%)", "scale": "linear", "unit": "%", "unit_status": "stated", "tick_step": "2"},
                {"name": "y", "label": "Stress (MPa)", "scale": "linear", "unit": "MPa", "unit_status": "stated", "tick_step": "2"},
            ],
            "series": [{
                "name": "synthetic curve",
                "legend": "single solid blue line (no legend box in image)",
                "points": [
                    {"x": 2, "y": 2, "evidence": {"method": "pixel-calibrated", "location": "panel (a) pixel (92,164) ~ tick 2,2"}},
                    {"x": 5, "y": 5, "evidence": {"method": "pixel-calibrated", "location": "panel (a) pixel (170,110) ~ tick 5,5"}},
                    {"x": 8, "y": 8, "evidence": {"method": "pixel-calibrated", "location": "panel (a) pixel (248,56) ~ tick 8,8"}},
                ],
            }],
            "features": [{"name": "curve endpoints", "value": "(0,0) to (10,10)", "evidence": {"location": "panel (a) axes corners"}}],
            "qualitative_reading": "A single solid line rises linearly from (0,0) to (10,10); tick spacing is uniform on both axes; no error bars or annotations are visible.",
            "evidence": [{"location": "panel (a) plot area", "what": "three points read against tick marks; axes endpoints at pixel (40,200) and (300,20)"}],
            "limitations": ["no error bars visible", "pixel reading approximate (+/-0.2 units)"],
        }],
        "tables": [
            {"table_id": "SYN-P001", "caption_or_source": t1.get("caption") or "Table 1", "columns": t1["columns"],
             "rows": t1["rows"], "units": t1.get("units", ""), "notes": "copied verbatim from material.json"},
            {"table_id": "SYN-P002", "caption_or_source": t2.get("caption") or "Table 2", "columns": t2["columns"],
             "rows": t2["rows"], "units": t2.get("units", ""), "notes": "copied verbatim from material.json"},
        ],
        "claims": [
            {"claim_id": "K01", "claim": "Table 1 reports PLA tensile strength 45.2 MPa.", "kind": "direct_read",
             "source_id": "SYN-P001", "location": "row 1, column 'Tensile strength (MPa)'", "quote": "45.2",
             "reading_method": "table_literal", "uncertainty": "last digit per source table"},
            {"claim_id": "K02", "claim": "The plotted line passes through stress 5 MPa at strain 5% (synthetic).", "kind": "direct_read",
             "source_id": "artifacts/SYN-fig1.png", "location": "panel (a) x tick 5, y tick 5",
             "evidence": "line crosses the grid position x=170 px, y=110 px", "reading_method": "pixel_calibrated",
             "uncertainty": "+/-0.3 MPa from +/-0.5 px calibration"},
            {"claim_id": "K03", "claim": "The plotted stress increases monotonically with strain in the synthetic figure.", "kind": "inferred",
             "source_id": "artifacts/SYN-fig1.png", "location": "panel (a) full curve",
             "basis": "three read points (2,2), (5,5), (8,8) lie on a straight line and the line has no visible reversal"},
            {"claim_id": "K04", "claim": "Uncertainty/error bars of the plotted curve cannot be determined from the image.", "kind": "cannot_determine",
             "source_id": "artifacts/SYN-fig1.png", "location": "panel (a) plot area",
             "why_not": "no error bars, replicates or uncertainty band are drawn in the supplied image"},
            {"claim_id": "K05", "claim": "ABS has the largest elongation (8.4%) in Table 1.", "kind": "direct_read",
             "source_id": "SYN-P001", "location": "rows 1-3, column 'Elongation (%)'", "quote": "8.4",
             "reading_method": "table_literal", "uncertainty": "none beyond table precision"},
        ],
        "uncertainties": [
            "Figure 1 has no error bars; pixel readings are approximate (+/-0.2 units)",
            "Figure 2 is caption-only in the package; no pixels supplied",
        ],
        "unprovided_figures": [
            {"figure": "Figure 2", "reason": "caption only in material text; no image supplied in the package"}
        ],
        "contract_fields": {},
    }
    (wk / "reading.json").write_text(json.dumps(reading, ensure_ascii=False, indent=2), encoding="utf-8")

    case = jload(inp / "case.json")
    errors, warnings = validate_result(reading, inv, tabs, case)
    check("validator accepts synthetic reading", not errors, "; ".join(errors[:4]))
    r = run([str(HERE / "validate_result.py"), "--result", str(wk / "reading.json"),
             "--inventory", str(wk / "inventory.json"), "--tables", str(wk / "tables.json"),
             "--case", str(inp / "case.json")])
    check("validate_result.py exit 0", "RESULT: PASS" in r.stdout)

    r = run([str(HERE / "build_result.py"), "--work", str(wk), "--out", str(out), "--input", str(inp)])
    check("build prints STATUS answered", "STATUS answered" in r.stdout, r.stdout[:300])
    for name in ("reading_report.md", "figures.json", "tables.json", "claims.json", "evidence.json",
                 "run_notes.md", "result.json"):
        check(f"artifact {name} exists", (out / name).exists())
    res = jload(out / "result.json")
    check("result.json has case_id", res.get("case_id") == "SYN-C01")
    check("result.json has all contract fields",
          {"case_id", "status", "result", "claims", "uncertainties"} <= set(res.keys()))
    check("result.json claims count 5", len(res.get("claims", [])) == 5)
    check("result.json has figures and tables", len(res["result"].get("figures", [])) == 1 and
          len(res["result"].get("tables", [])) == 2)
    rep = (out / "reading_report.md").read_text(encoding="utf-8")
    check("report covers required image and tables", "artifacts/SYN-fig1.png" in rep and
          "SYN-P001" in rep and "SYN-P002" in rep)
    check("report lists unprovided Figure 2", "Figure 2" in rep and "caption only" in rep)
    check("report keeps literal table cells", "45.2" in rep and "1.20" in rep)
    check("output files all text", all(p.suffix.lower() in {".md", ".json", ".txt"} for p in out.iterdir() if p.is_file()))

    # 5. negative mutations
    def expect_fail(name, mutate):
        m = copy.deepcopy(reading)
        mutate(m)
        errs, _ = validate_result(m, inv, tabs, case)
        check("rejects: " + name, bool(errs), "accepted invalid reading")

    expect_fail("missing required image", lambda m: m["figures"].clear())
    expect_fail("image sha mismatch", lambda m: m["figures"][0].update({"sha256": "0" * 64}))
    expect_fail("bad figure kind", lambda m: m["figures"][0].update({"kind": "unknown_kind"}))
    expect_fail("quantitative without axes", lambda m: m["figures"][0].update({"axes": []}))
    expect_fail("axis without unit_status", lambda m: m["figures"][0]["axes"][0].pop("unit_status"))
    expect_fail("not_stated unit without note", lambda m: m["figures"][0]["axes"][0].update(
        {"unit": "", "unit_status": "not_stated"}))
    expect_fail("point without evidence method", lambda m: m["figures"][0]["series"][0]["points"][0].update({"evidence": {}}))
    expect_fail("quantitative=false without reason", lambda m: m["figures"][0].update(
        {"quantitative": False, "not_quantitative_reason": ""}))
    expect_fail("table rows altered", lambda m: m["tables"][0]["rows"][0].__setitem__(1, "45.3"))
    expect_fail("table columns altered", lambda m: m["tables"][0]["columns"].__setitem__(1, "Strength"))
    expect_fail("invented table id", lambda m: m["tables"].append(
        {"table_id": "SYN-P999", "columns": ["a"], "rows": [["1"]], "caption_or_source": "made up"}))
    expect_fail("missing required table", lambda m: m["tables"].pop())
    expect_fail("claim direct_read table quote not in table", lambda m: m["claims"][0].update({"quote": "99.9"}))
    expect_fail("claim unknown source", lambda m: m["claims"][0].update({"source_id": "artifacts/nope.png"}))
    expect_fail("claim direct_read image missing method", lambda m: m["claims"][1].pop("reading_method"))
    expect_fail("claim inferred missing basis", lambda m: m["claims"][2].pop("basis"))
    expect_fail("claim cannot_determine missing why_not", lambda m: m["claims"][3].pop("why_not"))
    expect_fail("unprovided figure is actually required", lambda m: m["unprovided_figures"].append(
        {"figure": "artifacts/SYN-fig1.png", "reason": "pretend missing"}))
    expect_fail("unprovided figure with constructed points", lambda m: m["unprovided_figures"][0].update(
        {"points": [{"x": 1, "y": 2}]}))
    expect_fail("empty claims", lambda m: m["claims"].clear())
    expect_fail("uncertainties wrong type", lambda m: m.update({"uncertainties": "none"}))
    expect_fail("status answered with missing table", lambda m: m["tables"].pop())
    expect_fail("duplicate claim id", lambda m: m["claims"][1].update({"claim_id": "K01"}))

    # 6. build refuses without reading.json
    (wk / "reading.json").rename(wk / "reading.json.bak")
    r = run([str(HERE / "build_result.py"), "--work", str(wk), "--out", str(sc / "out_missing"),
             "--input", str(inp)], expect=None)
    check("build refuses when reading.json missing", r.returncode != 0 and not (sc / "out_missing" / "result.json").exists())
    (wk / "reading.json.bak").rename(wk / "reading.json")

    # 7. publish example (text only)
    if a.publish_example:
        dest = root / "examples" / "example_output"
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        for p in sorted(out.iterdir()):
            if p.is_file() and p.suffix.lower() in {".md", ".json", ".txt"}:
                shutil.copy2(p, dest / p.name)
        shutil.copy2(wk / "reading.json", dest / "reading.input.example.json")
        print("PUBLISHED", dest)

    for p in (root / "scripts").rglob("__pycache__"):
        shutil.rmtree(p, ignore_errors=True)

    failed = [c for c in CHECKS if not c[1]]
    print(f"\nRESULT: {'PASS' if not failed else 'FAIL'} ({len(CHECKS) - len(failed)}/{len(CHECKS)} checks)")
    if failed:
        for name, _, detail in failed:
            print("  FAILED:", name, detail)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
