#!/usr/bin/env python3
"""Reuse the confirmed style for a newly added or replaced figure (no style re-decision).

Usage:
    python3 scripts/upsert_figure.py --work /app/work --figure /input/inputs/series/series_d.svg \
        --out /app/output [--name series_d] [--replace] [--no-assets]

It reuses <work>/style_config.json (+ terms.csv if the original case had one, + assets_map and
asset files if present) on the new SVG, runs apply_style.py in an isolated temp work dir,
rasterises a PNG preview, and writes <out>/<name>.svg + <out>/<name>.png + <out>/upsert_log.json
(appending an entry to figure_manifest.json when it exists). Exits non-zero if the result
violates the style (colour/font/size/stroke) so a bad addition cannot silently drift.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import svg_model as M  # noqa: E402
import svg_raster  # noqa: E402
from finalize import scan_output_svg  # noqa: E402
from apply_style import is_neutral  # noqa: E402


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--figure", required=True)
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--name", default="")
    ap.add_argument("--replace", action="store_true", help="overwrite existing <name>.svg/png")
    ap.add_argument("--no-assets", action="store_true")
    ap.add_argument("--scale", type=float, default=2.0)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    work = Path(a.work)
    out = Path(a.out)
    new_fig = Path(a.figure)
    if not new_fig.is_file():
        print("ERROR: new figure not found:", new_fig); return 2
    profile_p = work / "style_config.json"
    brief_p = work / "case_brief.json"
    if not profile_p.is_file():
        print("ERROR: style_config.json missing in", work, "; run the pipeline first"); return 2
    profile = json.loads(profile_p.read_text(encoding="utf-8"))
    brief = json.loads(brief_p.read_text(encoding="utf-8")) if brief_p.is_file() else {}
    name = a.name or new_fig.stem
    target_svg = out / f"{name}.svg"
    if target_svg.exists() and not a.replace:
        print(f"ERROR: {target_svg} exists; pass --replace to overwrite (recorded in upsert_log)"); return 2

    with tempfile.TemporaryDirectory(prefix="upsert_") as td:
        tmp = Path(td)
        tin = tmp / "input"
        twork = tmp / "work"
        (tin / "assets").mkdir(parents=True, exist_ok=True)
        twork.mkdir(parents=True)
        shutil.copyfile(new_fig, tin / f"{name}.svg")
        files = {"figures": [f"{name}.svg"], "assets": [], "style": "", "assets_map": "",
                 "terms": "", "task_md": ""}
        # carry over terms / assets_map / asset files from the original case
        if brief.get("input_dir"):
            inp = Path(brief["input_dir"])
            for key in ("terms",):
                rel = (brief.get("files") or {}).get(key) or ""
                if rel and (inp / rel).is_file():
                    shutil.copyfile(inp / rel, tin / Path(rel).name)
                    files[key] = Path(rel).name
            if not a.no_assets and (brief.get("files") or {}).get("assets_map"):
                rel = brief["files"]["assets_map"]
                if (inp / rel).is_file():
                    shutil.copyfile(inp / rel, tin / "assets_map.json")
                    files["assets_map"] = "assets_map.json"
                    for arel in (brief.get("files") or {}).get("assets") or []:
                        ap_ = inp / arel
                        if ap_.is_file():
                            dst = tin / "assets" / ap_.name
                            shutil.copyfile(ap_, dst)
                            files["assets"].append(f"assets/{ap_.name}")
                    # rewrite asset paths in copied map if they referenced directories
                    am = json.loads((tin / "assets_map.json").read_text(encoding="utf-8", errors="replace"))
                    txt = json.dumps(am, ensure_ascii=False)
                    for arel in (brief.get("files") or {}).get("assets") or []:
                        txt = txt.replace(arel, f"assets/{Path(arel).name}")
                    (tin / "assets_map.json").write_text(txt, encoding="utf-8")
        shutil.copyfile(profile_p, twork / "style_config.json")
        (twork / "inventory.json").write_text(json.dumps({"figures": {}}), encoding="utf-8")
        tb = dict(brief) if brief else {}
        tb.update({"case_id": profile.get("case_id", "case"), "input_dir": str(tin),
                   "files": files, "output_contract": {}})
        (twork / "case_brief.json").write_text(json.dumps(tb, ensure_ascii=False, indent=1),
                                               encoding="utf-8")
        cmd = [sys.executable, str(HERE / "apply_style.py"), "--work", str(twork), "--quiet",
               "--no-append"]
        r = subprocess.run(cmd, capture_output=True, text=True)
        ns = twork / "normalized" / f"{name}.svg"
        if r.returncode != 0 or not ns.is_file():
            print("ERROR: apply_style failed:", (r.stdout + r.stderr)[-1200:]); return 1
        changes = json.loads((twork / "changes" / f"{name}.json").read_text(encoding="utf-8"))

        # verify against the canonical style
        scan = scan_output_svg(ns)
        palette = set(profile.get("palette_hex") or [])
        canon_font = ((profile.get("fonts") or {}).get("families") or [None])[0]
        size_set = [float(x) for x in ((profile.get("fonts") or {}).get("sizes") or [])]
        size_snap = bool((profile.get("fonts") or {}).get("size_snap")) and bool(size_set)
        stroke_set = [float(x) for x in (profile.get("stroke_widths") or [])]
        problems = []
        for hx in scan["colors"]:
            if palette and hx not in palette and not (is_neutral(hx) and
                                                      all(M.color_distance(hx, p) > 90 for p in palette)):
                problems.append(f"colour {hx} outside palette")
        if canon_font:
            for fam in scan["fonts"]:
                if fam != canon_font:
                    problems.append(f"font {fam} != {canon_font}")
        if size_snap:
            for s in scan["sizes"]:
                if min(abs(float(s) - v) for v in size_set) > 0.01:
                    problems.append(f"font-size {s} not on scale")
        if stroke_set:
            for s in scan["strokes"]:
                if min(abs(float(s) - v) for v in stroke_set) > 0.01:
                    problems.append(f"stroke-width {s} not on scale")
        if problems:
            print("UPSERT FAIL (style drift):", problems); return 1

        out.mkdir(parents=True, exist_ok=True)
        old_sha = sha(target_svg) if target_svg.exists() else ""
        shutil.copyfile(ns, target_svg)
        png = out / f"{name}.png"
        pres = svg_raster.rasterize(target_svg, png, scale=a.scale)
        if not pres.get("ok"):
            print("WARNING: preview rasterisation not available:", pres)
        entry = {
            "figure": name, "input": str(new_fig), "replaced": bool(old_sha),
            "output_svg": target_svg.name, "output_png": png.name if pres.get("ok") else "",
            "sha256_svg": sha(target_svg), "sha256_png": sha(png) if pres.get("ok") else "",
            "old_sha256_svg": old_sha,
            "canvas": scan["canvas"], "colors": sorted(scan["colors"]),
            "fonts": scan["fonts"], "sizes": scan["sizes"], "strokes": scan["strokes"],
            "labels": len(scan["labels"]), "assets": scan["assets"],
            "style_check": "PASS", "preview": pres,
            "changes": {k: v for k, v in changes.items()
                        if k in ("color_map", "font_map", "font_size_map", "stroke_width_map",
                                 "term_replacements", "assets", "labels_before", "labels_after")},
            "reused": {"style_config": str(profile_p), "palette_source": profile.get("palette_source"),
                       "font": canon_font},
            "at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        log_p = out / "upsert_log.json"
        log = {"case_id": profile.get("case_id", "case"), "upserts": []}
        if log_p.is_file():
            try:
                log = json.loads(log_p.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                pass
        log.setdefault("upserts", []).append(entry)
        log_p.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
        man_p = out / "figure_manifest.json"
        if man_p.is_file():
            try:
                man = json.loads(man_p.read_text(encoding="utf-8"))
                man.setdefault("figures", []).append({
                    "figure": name, "input": str(new_fig), "output_svg": f"{name}.svg",
                    "output_png": f"{name}.png" if pres.get("ok") else "",
                    "canvas_after": scan["canvas"], "palette_after": sorted(scan["colors"]),
                    "fonts_after": scan["fonts"], "font_sizes_after": scan["sizes"],
                    "stroke_widths_after": scan["strokes"], "preview": pres,
                    "sha256_svg": entry["sha256_svg"], "sha256_png": entry["sha256_png"],
                    "added_by": "upsert_figure.py", "style_check": "PASS",
                })
                man_p.write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
            except Exception:  # noqa: BLE001
                pass
        if not a.quiet:
            print(f"UPSERT PASS: {name}.svg (+ {name}.png, {pres.get('backend', 'no-preview')}) | "
                  f"colors={sorted(scan['colors'])} | font={scan['fonts']} | "
                  f"labels={len(scan['labels'])} | assets={len(scan['assets'])}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
