#!/usr/bin/env python3
"""Discover the runtime case for G01 (series figures: assets + style unification).

Usage:
    python3 scripts/read_case.py --input /input --work /app/work [--case /input/case.json]

Writes <work>/case_brief.json:
    case_id, output_contract, task_instruction, input_dir,
    files: {figures: [...], assets: [...], style: "...", assets_map: "...", terms: "...", task_md: "..."}
    figure_meta / asset_meta: [{name, path, bytes, sha256}]
Discovery rules (tolerant, because hidden case layouts vary):
  - style.json / *style*.json  -> style file
  - assets_map.json / *asset*map*.json -> asset mapping
  - terms.csv / *term*.csv / glossary*.csv -> terminology
  - .svg files referenced by assets_map, or under an assets/icons folder, are ASSETS
  - remaining .svg files are FIGURES (series_* names preferred)
  - case.json keys (style / assets_map / figures / assets / files) are honoured first
Agent overrides: write work/case_overrides.json with any of the keys figures/assets/style/
assets_map/terms to replace the discovered values (relative to /input or absolute).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

SKIP_NAMES = {"case.json", "task.md", "output-contract.md", "resources.yaml"}


def jload(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8", errors="replace"))
    except Exception:  # noqa: BLE001
        return None


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def find_files(inp: Path) -> list[Path]:
    out = []
    for p in sorted(inp.rglob("*")):
        if not p.is_file():
            continue
        if any(part in ("__pycache__", ".git") for part in p.parts):
            continue
        out.append(p)
    return out


def strings_ending_svg(obj) -> set[str]:
    found = set()
    if isinstance(obj, dict):
        for v in obj.values():
            found |= strings_ending_svg(v)
    elif isinstance(obj, list):
        for v in obj:
            found |= strings_ending_svg(v)
    elif isinstance(obj, str):
        s = obj.strip()
        if re.search(r"\.(svg|png|jpe?g|webp)$", s, re.I):
            found.add(Path(s).name.lower())
    return found


def role_of(stem: str, rel: str) -> str | None:
    low_stem, low_rel = stem.lower(), rel.lower()
    if re.search(r"style", low_stem) and low_stem.endswith(".json"):
        return "style"
    if re.search(r"asset.*map|map.*asset|assets\.json|material.*map", low_stem):
        return "assets_map"
    if low_stem.endswith((".csv", ".tsv")) and re.search(r"term|glossar|lexicon|vocab", low_stem):
        return "terms"
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--case", default="")
    a = ap.parse_args()
    inp = Path(a.input)
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    case_path = Path(a.case) if a.case else inp / "case.json"
    case = jload(case_path) if case_path.is_file() and not case_path.is_dir() else {}
    if case is None:
        case = {}
    all_files = find_files(inp)
    rels = [str(p.relative_to(inp)) for p in all_files]
    by_rel = {str(p.relative_to(inp)): p for p in all_files}
    task_md = next((r for r in rels if Path(r).name == "task.md"), "")

    # hints from case.json
    case_hints = {}
    if isinstance(case, dict):
        for key in ("figures", "figure_files", "series", "assets", "asset_files", "style",
                    "style_file", "assets_map", "asset_map", "materials_map", "terms", "terms_file"):
            if key in case:
                case_hints[key] = case[key]

    role_files: dict[str, str] = {}
    svg_files = [r for r in rels if r.lower().endswith(".svg")]
    for r in rels:
        stem = Path(r).stem
        low_stem = Path(r).name.lower()
        if low_stem in SKIP_NAMES or r == task_md:
            continue
        if low_stem.endswith(".json"):
            if low_stem in ("style.json",) or re.search(r"style", low_stem):
                role_files.setdefault("style", r)
                continue
            if re.search(r"asset.*map|map.*asset|materials?_map|objects.*map", low_stem):
                role_files.setdefault("assets_map", r)
                continue
        if low_stem.endswith((".csv", ".tsv")) and re.search(r"term|glossar|lexicon|vocab", low_stem):
            role_files.setdefault("terms", r)
    # case.json hints override discovery
    for k, v in case_hints.items():
        vals = v if isinstance(v, list) else [v]
        for x in vals:
            if not isinstance(x, str):
                continue
            cand = [r for r in rels if r == x or r.endswith("/" + x) or Path(r).name == Path(x).name]
            if not cand:
                continue
            if k in ("style", "style_file"):
                role_files["style"] = cand[0]
            elif k in ("assets_map", "asset_map", "materials_map"):
                role_files["assets_map"] = cand[0]
            elif k in ("terms", "terms_file"):
                role_files["terms"] = cand[0]
            elif k in ("figures", "figure_files", "series"):
                for c in cand:
                    if c.lower().endswith(".svg"):
                        role_files.setdefault("_figure_hint", c)
            elif k in ("assets", "asset_files"):
                for c in cand:
                    if c.lower().endswith(".svg"):
                        role_files.setdefault("_asset_hint", c)

    asset_names: set[str] = set()
    amap_rel = role_files.get("assets_map")
    if amap_rel:
        am = jload(by_rel[amap_rel])
        if am is not None:
            asset_names |= strings_ending_svg(am)
    # heuristics: folder names and non-series prefixes
    assets, figures = [], []
    for r in svg_files:
        low = r.lower()
        name = Path(r).name.lower()
        is_asset = False
        if name in asset_names:
            is_asset = True
        if re.search(r"(^|/)(assets?|icons?|materials?|clips?|figma?)/", low):
            is_asset = True
        if is_asset:
            assets.append(r)
        else:
            figures.append(r)
    # explicit hints
    hint_fig = role_files.get("_figure_hint")
    hint_asset = role_files.get("_asset_hint")
    if hint_fig and hint_fig in figures and len(figures) > 1:
        figures = [hint_fig] + [f for f in figures if f != hint_fig]
    if hint_asset:
        if hint_asset in figures:
            figures.remove(hint_asset); assets.append(hint_asset)
    # series_* preference: if both series_* files and other svgs exist and no assets_map, treat
    # non-series svgs as assets only when assets_map hints or assets folder exists
    series = [r for r in figures if re.search(r"series|figure|fig[_-]", Path(r).name.lower())]
    if series:
        figures = series
    if not figures:
        figures = list(svg_files)
    if not assets:
        # stem base names referenced in style.json maybe
        pass
    # drop duplicates, keep order
    figures = list(dict.fromkeys(figures))
    assets = [x for x in dict.fromkeys(assets) if x not in figures]

    # overrides
    ov_path = work / "case_overrides.json"
    if ov_path.is_file():
        ov = jload(ov_path) or {}
        for k in ("figures", "assets"):
            if isinstance(ov.get(k), list):
                lst = []
                for x in ov[k]:
                    cand = [r for r in rels if r == x or r.endswith("/" + x) or Path(r).name == Path(x).name]
                    lst.append(cand[0] if cand else x)
                if k == "figures":
                    figures = lst
                else:
                    assets = lst
        for k in ("style", "assets_map", "terms"):
            if ov.get(k):
                cand = [r for r in rels if r == ov[k] or r.endswith("/" + ov[k]) or Path(r).name == Path(ov[k]).name]
                role_files[k] = cand[0] if cand else ov[k]

    def meta(r: str) -> dict:
        p = by_rel.get(r)
        if not p:
            return {"name": Path(r).stem, "path": r, "exists": False}
        return {"name": Path(r).stem, "path": r, "bytes": p.stat().st_size, "sha256": sha(p),
                "exists": True}

    brief = {
        "case_id": str(case.get("case_id") or case.get("id") or "case") if isinstance(case, dict) else "case",
        "topic_title": (case.get("topic_title") or case.get("title") or "") if isinstance(case, dict) else "",
        "domain": (case.get("domain") or "") if isinstance(case, dict) else "",
        "task_instruction": (case.get("task_instruction") or case.get("instruction") or "")
                            if isinstance(case, dict) else "",
        "output_contract": (case.get("output_contract") or {}) if isinstance(case, dict) else {},
        "input_dir": str(inp),
        "files": {
            "figures": figures, "assets": assets,
            "style": role_files.get("style", ""), "assets_map": role_files.get("assets_map", ""),
            "terms": role_files.get("terms", ""), "task_md": task_md,
        },
        "figure_meta": [meta(r) for r in figures],
        "asset_meta": [meta(r) for r in assets],
        "all_files": rels,
        "raw_case": case,
    }
    (work / "case_brief.json").write_text(json.dumps(brief, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
    print("CASE", brief["case_id"], "|", brief["topic_title"], "|", brief["domain"])
    print("figures:", figures)
    print("assets:", assets)
    print("style:", brief["files"]["style"] or "(none)", "| assets_map:",
          brief["files"]["assets_map"] or "(none)", "| terms:", brief["files"]["terms"] or "(none)")
    print("output_contract keys:", ", ".join(brief["output_contract"].keys()) or "(none)")
    print("wrote", work / "case_brief.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
