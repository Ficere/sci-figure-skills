#!/usr/bin/env python3
"""End-to-end self-check for G01 (synthetic series-figure case; NOT a hidden case).

Usage:
    python3 scripts/selfcheck.py --work /app/work [--examples examples]

Requires Pillow (for PNG previews) — run with the interpreter that has PIL, e.g. the
DSH bundled python. Runs read_case -> svg_inventory -> style_profile -> apply_style ->
finalize -> upsert_figure on examples/synthetic_case (invented style/assets/figures),
asserts style consistency, label preservation, asset usage, determinism, reuse on a
new figure, and negative tests that each break one rule.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import svg_model as M  # noqa: E402
from finalize import scan_output_svg  # noqa: E402
from apply_style import is_neutral  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> bool:
    RESULTS.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + ((" — " + detail) if detail else ""))
    return bool(cond)


def run(script: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(HERE / script), *args],
                          capture_output=True, text=True)


def jload(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def jdump(p: Path, obj):
    Path(p).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def svg_remove_data_asset(path: Path, asset_suffix: str) -> int:
    root, _ = M.parse_svg(path)
    pm = {id(c): p for p in root.iter() for c in list(p)}
    removed = 0
    for el in list(root.iter()):
        if M.local(el.tag) == "g" and str(M.get_attr(el, "data-asset") or "").endswith(asset_suffix):
            p = pm.get(id(el))
            if p is not None:
                p.remove(el)
                removed += 1
    M.write_svg(root, path)
    return removed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--examples", default=str(ROOT / "examples"))
    a = ap.parse_args()
    work = Path(a.work)
    ex = Path(a.examples)
    syn = ex / "synthetic_case"
    if not (syn / "input" / "case.json").is_file():
        print("ERROR: synthetic case missing at", syn); return 2
    try:
        import PIL  # type: ignore  # noqa: F401
    except Exception:  # noqa: BLE001
        print("ERROR: Pillow is required for the self-check previews (run with the bundled python)")
        return 2
    base = work / "_selfcheck"
    if base.exists():
        shutil.rmtree(base)
    run_dir = base / "run"
    inp = run_dir / "input"
    wdir = run_dir / "work"
    out = run_dir / "output"
    shutil.copytree(syn / "input", inp)
    wdir.mkdir(parents=True)

    r = run("probe_env.py", "--work", str(wdir))
    check("probe_env runs", r.returncode == 0, r.stdout.strip().splitlines()[0] if r.stdout.strip() else r.stderr[-200:])
    r = run("read_case.py", "--input", str(inp), "--work", str(wdir))
    brief = jload(wdir / "case_brief.json", {})
    check("read_case discovers 2 figures, 3 assets, style, assets_map, terms",
          r.returncode == 0 and [Path(x).name for x in brief.get("files", {}).get("figures", [])] ==
          ["series_a.svg", "series_b.svg"]
          and len(brief["files"]["assets"]) == 3
          and brief["files"]["style"] == "style.json"
          and brief["files"]["assets_map"] == "assets_map.json"
          and brief["files"]["terms"] == "terms.csv",
          f"figures={brief.get('files', {}).get('figures')} assets={brief.get('files', {}).get('assets')}")
    r = run("svg_inventory.py", "--work", str(wdir))
    inv = jload(wdir / "inventory.json", {})
    check("inventory parses both figures", r.returncode == 0 and len(inv.get("figures", {})) == 2)
    fa = inv["figures"]["series_a.svg"]
    check("inventory finds colors/fonts/labels in series_a",
          len(fa["colors"]) >= 5 and set(fa["font_families"]) == {"Times New Roman", "Arial"}
          and len(fa["labels"]) >= 4,
          f"colors={len(fa['colors'])} fonts={list(fa['font_families'])} labels={len(fa['labels'])}")
    r = run("style_profile.py", "--work", str(wdir))
    profile = jload(wdir / "style_config.json", {})
    check("style_profile extracts palette/fonts/sizes/stroke/background",
          r.returncode == 0
          and set(profile.get("palette_hex", [])) >= {"#1f77b4", "#ff7f0e", "#2ca02c", "#333333", "#7f7f7f"}
          and profile["fonts"]["families"] == ["DejaVu Sans"]
          and profile["fonts"]["sizes"] == [11, 14, 20]
          and profile["fonts"]["size_snap"] is True
          and profile["stroke_widths"] == [1.6]
          and profile["background"] == "#ffffff",
          f"palette={profile.get('palette_hex')} fonts={profile.get('fonts')} strokes={profile.get('stroke_widths')}")
    r = run("apply_style.py", "--work", str(wdir))
    summary = jload(wdir / "apply_summary.json", {})
    placed = {(p["object"], p["asset"]): p["count"] for p in summary.get("asset_placements", [])}
    check("apply_style runs and places all 3 assets",
          r.returncode == 0 and len(placed) == 3 and not summary.get("asset_unplaced"),
          f"placed={placed} unplaced={summary.get('asset_unplaced')}")
    check("sample_tube used twice in series_a (count requirement)",
          any(k[0] == "sample_tube" and v >= 2 for k, v in placed.items()), str(placed))
    ca = jload(wdir / "changes" / "series_a.json", {})
    check("colors mapped to palette",
          "#4472c4" in ca["color_map"] and ca["color_map"]["#4472c4"]["to"] == "#1f77b4"
          and "#ed7d31" in ca["color_map"] and ca["color_map"]["#ed7d31"]["to"] == "#ff7f0e")
    check("fonts unified (Times/Arial -> DejaVu Sans)",
          "Arial" in ca["font_map"] or "Times New Roman" in ca["font_map"])
    check("sizes snapped to style scale", "22" in ca["font_size_map"] and "15" in ca["font_size_map"])
    check("stroke widths snapped to 1.6", len(ca["stroke_width_map"]) >= 2 and
          all(v == "1.6" for v in ca["stroke_width_map"].values()))
    check("terms applied (离心管->样本管)", ca["term_replacements"].get("离心管", 0) >= 2)
    check("placeholder group replaced (sample_tube)", any(
        x["object"] == "sample_tube" and x["action"] == "replaced_group_children" for x in ca["assets"]))
    # labels inside placeholder group? none; labels must be preserved by finalize anyway

    r = run("finalize.py", "--work", str(wdir), "--output", str(out))
    val = jload(wdir / "validation.json", {})
    check("finalize PASS", r.returncode == 0 and val.get("status") == "PASS",
          f"rc={r.returncode} violations={[v['code'] for v in val.get('violations', [])]}")
    if val.get("violations"):
        print(r.stdout[-2500:])
    expected_files = {"series_a.svg", "series_b.svg", "series_a.png", "series_b.png",
                      "style_config.json", "asset_mapping.json", "terminology.json",
                      "figure_manifest.json", "change_log.json", "audit_report.md",
                      "validation.json", "result.json"}
    files = {p.name for p in out.iterdir() if p.is_file()}
    check("all deliverables present & non-empty",
          expected_files <= files and all((out / f).stat().st_size > 0 for f in expected_files),
          f"missing={sorted(expected_files - files)}")
    result = jload(out / "result.json", {})
    contract = brief.get("output_contract", {})
    check("result has case_id + all contract keys",
          result.get("case_id") == brief["case_id"] and all(k in result for k in contract),
          f"keys_missing={sorted(set(contract) - set(result))}")
    check("result.figures is the svg+png list",
          isinstance(result.get("figures"), list) and "series_a.svg" in result["figures"]
          and "series_a.png" in result["figures"])
    # style checks on outputs
    palette = set(profile["palette_hex"])
    sa = scan_output_svg(out / "series_a.svg")
    sb = scan_output_svg(out / "series_b.svg")
    check("output colors within palette (+neutral kept)",
          all(c in palette or is_neutral(c) for c in sa["colors"]) and
          all(c in palette or is_neutral(c) for c in sb["colors"]),
          f"A={sorted(sa['colors'])} B={sorted(sb['colors'])}")
    check("output fonts all canonical", set(sa["fonts"]) == {"DejaVu Sans"} and
          set(sb["fonts"]) == {"DejaVu Sans"}, f"{sa['fonts']} / {sb['fonts']}")
    check("output sizes on canonical scale", set(sa["sizes"]) <= {"11", "14", "20"} and
          set(sb["sizes"]) <= {"11", "14", "20"}, f"{sa['sizes']} / {sb['sizes']}")
    check("output stroke widths all 1.6", set(sa["strokes"]) == {"1.6"} and
          set(sb["strokes"]) == {"1.6"}, f"{sa['strokes']} / {sb['strokes']}")
    check("output labels preserved (A: 5->5, B: 4->4)",
          len(sa["labels"]) == 5 and len(sb["labels"]) == 4,
          f"A={sa['labels']} B={sb['labels']}")
    check("output labels use canonical terms",
          "样本管" in sa["labels"] and "离心管" not in sa["labels"]
          and "读板机" in sb["labels"] and "酶标仪" not in sb["labels"])
    check("assets present in outputs",
          any(a["asset"].endswith("sample_tube.svg") for a in sa["assets"])
          and any(a["asset"].endswith("incubator.svg") for a in sb["assets"])
          and any(a["asset"].endswith("plate_reader.svg") for a in sa["assets"]),
          f"A={sa['assets']} B={sb['assets']}")
    man = jload(out / "figure_manifest.json", {})
    check("manifest records before/after canvas + sha",
          len(man.get("figures", [])) == 2 and all(
              x.get("sha256_svg") and x.get("canvas_before") and x.get("canvas_after")
              for x in man["figures"]))
    check("PNG previews non-blank",
          all((val["figures"][n]["preview"].get("nonwhite_ratio") or 0) > 0.002 for n in val["figures"]),
          str({n: val["figures"][n]["preview"].get("size") for n in val["figures"]}))
    check("orientation preserved (width>height)",
          all(x["canvas_after"]["width"] > x["canvas_after"]["height"] for x in man["figures"]))
    am = jload(out / "asset_mapping.json", {})
    check("asset_mapping lists 3 satisfied entries",
          len(am.get("entries", [])) == 3 and all(e.get("satisfied") for e in am["entries"]))
    sc = jload(out / "style_config.json", {})
    check("style_config reusable (palette/fonts/rules/reuse)",
          sc.get("palette_hex") and sc.get("fonts", {}).get("families") and sc.get("reuse", {}).get("how_to_add_a_figure"))
    cl = jload(out / "change_log.json", {})
    check("change_log has per-figure changes", len(cl.get("per_figure", {})) == 2)

    # ---- determinism ----
    w2 = base / "det"
    shutil.copytree(wdir, w2)
    for f in ("normalized", "previews", "changes"):
        shutil.rmtree(w2 / f, ignore_errors=True)
    run("apply_style.py", "--work", str(w2), "--quiet")
    run("finalize.py", "--work", str(w2), "--output", str(base / "det_out"), "--quiet")
    same = all((wdir / "normalized" / f"{n}.svg").read_bytes() ==
               (w2 / "normalized" / f"{n}.svg").read_bytes() for n in ("series_a", "series_b"))
    check("deterministic SVG output (byte-identical on rerun)", same)

    # ---- upsert (new figure reuses confirmed style) ----
    new_fig = syn / "extra" / "series_c.svg"
    r = run("upsert_figure.py", "--work", str(wdir), "--figure", str(new_fig),
            "--out", str(out), "--name", "series_c")
    check("upsert_figure PASS on new figure", r.returncode == 0,
          (r.stdout + r.stderr).strip().splitlines()[-1] if (r.stdout + r.stderr).strip() else "")
    if r.returncode != 0:
        print(r.stdout[-1500:], r.stderr[-800:])
    ok_c = (out / "series_c.svg").is_file() and (out / "series_c.png").is_file()
    sc_c = scan_output_svg(out / "series_c.svg") if ok_c else {}
    check("new figure output exists (svg+png)", ok_c)
    check("new figure obeys style (palette/font/size/stroke)",
          ok_c and all(c in palette or is_neutral(c) for c in sc_c["colors"])
          and set(sc_c["fonts"]) == {"DejaVu Sans"}
          and set(sc_c["sizes"]) <= {"11", "14", "20"}
          and set(sc_c["strokes"]) == {"1.6"},
          f"fonts={sc_c.get('fonts')} sizes={sc_c.get('sizes')} strokes={sc_c.get('strokes')}")
    check("new figure kept its label and got mapped asset",
          "数据分析" in sc_c.get("labels", []) and
          any(a["asset"].endswith("plate_reader.svg") for a in sc_c.get("assets", [])))
    ul = jload(out / "upsert_log.json", {})
    check("upsert_log written", len(ul.get("upserts", [])) == 1 and
          ul["upserts"][0].get("style_check") == "PASS")
    r2 = run("upsert_figure.py", "--work", str(wdir), "--figure", str(new_fig),
             "--out", str(out), "--name", "series_c")
    check("upsert refuses overwrite without --replace", r2.returncode == 2, (r2.stdout + r2.stderr)[:120])

    # ---- negative tests ----
    def neg(name, mutate, expected, out_sub=None):
        w3 = base / ("neg_" + name)
        shutil.copytree(wdir, w3)
        mutate(w3)
        rr = run("finalize.py", "--work", str(w3), "--output", str(base / ("neg_out_" + name)),
                 "--quiet", "--no-png")
        vv = jload(w3 / "validation.json", {}) or {}
        got = {x["code"] for x in vv.get("violations", [])}
        check(f"NEG {name}: {expected}", rr.returncode == 1 and expected in got,
              f"rc={rr.returncode} got={sorted(got)[:6]}")

    def edit_text(path: Path, old: str, new: str, count=1):
        t = path.read_text(encoding="utf-8")
        path.write_text(t.replace(old, new, count), encoding="utf-8")

    neg("palette_violation", lambda w: edit_text(
        w / "normalized" / "series_a.svg", "</svg>",
        '  <rect x="560" y="300" width="10" height="10" fill="#ff00ff"/>\n</svg>'),
        "E_PALETTE_VIOLATION")
    neg("font_mismatch", lambda w: edit_text(
        w / "normalized" / "series_a.svg", 'font-family="DejaVu Sans"',
        'font-family="Comic Sans MS"'), "E_FONT_MISMATCH")

    def remove_label(w):
        edit_text(w / "normalized" / "series_b.svg", ">酶标仪</text>", "></text>".replace("></text>", ">读板机</text>"))
        # actually remove the whole text element for a distinct label
        p = w / "normalized" / "series_b.svg"
        root, _ = M.parse_svg(p)
        pm = {id(c): par for par in root.iter() for c in list(par)}
        for el in list(root.iter()):
            if M.local(el.tag) == "text" and M.element_text(el) == "实验流程 B：培养与检测（合成示例）":
                pm[id(el)].remove(el)
                break
        M.write_svg(root, p)
    neg("label_lost", remove_label, "E_LABEL_LOST")
    neg("asset_not_used", lambda w: svg_remove_data_asset(
        w / "normalized" / "series_b.svg", "incubator.svg"), "E_ASSET_NOT_USED")
    neg("term_variant_left", lambda w: edit_text(
        w / "normalized" / "series_a.svg", ">样本管</text>", ">离心管</text>"), "E_TERM_VARIANT_LEFT")
    neg("output_missing", lambda w: (w / "normalized" / "series_b.svg").unlink(), "E_OUTPUT_MISSING")

    def orientation_changed(w):
        p = w / "normalized" / "series_a.svg"
        edit_text(p, 'viewBox="0 0 640 360"', 'viewBox="0 0 360 640"')
        edit_text(p, 'width="640" height="360"', 'width="360" height="640"')
    neg("orientation_changed", orientation_changed, "E_ORIENTATION_CHANGED")

    # ---- ship example output (clearly marked synthetic) ----
    ex_out = ex / "example_output"
    if ex_out.exists():
        shutil.rmtree(ex_out)
    ex_out.mkdir(parents=True)
    # text-only package: PNG previews are produced at run time and are NOT shipped in the
    # Skill package (the submission contract forbids binary files); the runtime outputs of this
    # self-check are in work/_selfcheck/run/output.
    for f in ["series_a.svg", "series_b.svg", "style_config.json", "asset_mapping.json",
              "terminology.json", "figure_manifest.json", "change_log.json", "audit_report.md",
              "validation.json", "result.json", "series_c.svg", "upsert_log.json"]:
        if (out / f).is_file():
            shutil.copyfile(out / f, ex_out / f)
    (ex_out / "README.md").write_text(
        "# Example output (SYNTHETIC — self-check fixture, NOT a hidden/formal case result)\n\n"
        "Produced by `python3 scripts/selfcheck.py --work <work>` from `examples/synthetic_case/` "
        "(invented series figures, style, assets and terms). `series_c.svg` is the upsert-reuse "
        "demonstration. PNG previews (`series_a.png`, `series_b.png`, `series_c.png`) are rendered "
        "at run time and are intentionally NOT shipped here because the Skill package is text-only. "
        "It shows the interface and full flow only; not a prepared answer.\n",
        encoding="utf-8")

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    total = len(RESULTS)
    print(f"\nRESULT: {'PASS' if passed == total else 'FAIL'} ({passed}/{total} checks)")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
