#!/usr/bin/env python3
"""Derive a reusable style configuration from style.json + the series inventory.

Usage:
    python3 scripts/style_profile.py --work /app/work

The output <work>/style_config.json is the single source of truth for
apply_style.py / finalize.py / upsert_figure.py. It contains:
  palette[]            canonical colours (hex + role/path where available)
  color_direct_map{}   explicit raw->canonical colour replacements from style.json
  fonts{}              canonical families, optional size scale (snap), weight
  stroke_widths[]      canonical stroke widths (or mode-derived)
  background           canonical background colour if given
  raw_style            the original style.json (never discarded)
Unknown style.json shapes are tolerated: every colour-like string becomes a token,
every font-ish string a family, every numeric font size/stroke width a scale value.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import svg_model as M  # noqa: E402


def walk_json(obj, path=()):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk_json(v, path + (str(k),))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk_json(v, path + (str(i),))
    else:
        yield path, obj


def colorlike(v) -> bool:
    if not isinstance(v, str):
        return False
    s = v.strip()
    if not s or len(s) > 40:
        return False
    if s.startswith("url("):
        return False
    return M.normalize_color(s) is not None


def tokens_from_style(style: dict) -> dict:
    colors: list[dict] = []
    direct: dict[str, str] = {}
    fonts: list[str] = []
    sizes: list[float] = []
    strokes: list[float] = []
    background = None
    notes = []

    def role_for(path, val):
        keys = [p for p in path if not re.fullmatch(r"\d+", p)]
        role = keys[-1] if keys else "color"
        return role

    # direct color->color maps anywhere in the JSON
    def collect_direct(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if colorlike(k) and colorlike(v):
                    direct[M.normalize_color(k)] = M.normalize_color(v)
                elif isinstance(v, str) and colorlike(k) and not colorlike(v) and "->" in v:
                    parts = v.split("->")
                    if len(parts) == 2 and colorlike(parts[1]):
                        direct[M.normalize_color(k)] = M.normalize_color(parts[1])
                else:
                    collect_direct(v)
        elif isinstance(o, list):
            for v in o:
                collect_direct(v)

    collect_direct(style)

    for path, val in walk_json(style):
        low = " ".join(p.lower() for p in path)
        key = path[-1].lower() if path else ""
        if colorlike(val):
            role = role_for(path, val)
            if any(w in low for w in ("background", "bg", "paper", "canvas", "page")):
                background = M.normalize_color(val)
                notes.append(f"background={val} at {'.'.join(path)}")
            colors.append({"role": role, "hex": M.normalize_color(val),
                           "source_path": ".".join(path)})
            continue
        if isinstance(val, str) and any(w in low for w in ("font", "family", "typeface")):
            if any(w in low for w in ("family", "font", "typeface")) and not any(
                    w in key for w in ("size", "weight", "style", "line")):
                for fam in val.split(","):
                    fam = fam.strip().strip("'\"")
                    if fam and fam not in fonts and len(fam) < 60:
                        fonts.append(fam)
            continue
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            if any(w in low for w in ("font", "text", "label", "title")) and any(
                    w in low for w in ("size", "pt", "px", "scale")):
                if 4 <= float(val) <= 200:
                    sizes.append(float(val))
            elif any(w in low for w in ("stroke", "line", "border", "outline")) and any(
                    w in key for w in ("width", "thickness", "weight")):
                if 0 < float(val) <= 20:
                    strokes.append(float(val))
            continue
    # explicit palette entries kept first
    def palette_only(o):
        out = []
        if isinstance(o, dict):
            for k, v in o.items():
                if colorlike(v):
                    out.append({"role": str(k), "hex": M.normalize_color(v), "source_path": "palette"})
                elif isinstance(v, (dict, list)):
                    out += palette_only(v)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                if colorlike(v):
                    out.append({"role": f"palette_{i}", "hex": M.normalize_color(v), "source_path": "palette"})
                elif isinstance(v, dict):
                    out += palette_only(v)
        return out
    explicit = []
    for k in ("palette", "colors", "color_palette", "theme", "swatches", "color_map"):
        if k in style:
            explicit += palette_only(style[k])
    ordered = []
    seen = set()
    for rec in explicit + colors:
        if rec["hex"] and rec["hex"] not in seen:
            seen.add(rec["hex"])
            ordered.append(rec)
    # de-dup fonts/sizes/strokes preserving order
    def uniq(vals):
        out = []
        for v in vals:
            if v not in out:
                out.append(v)
        return out
    return {"palette": ordered, "direct": direct, "fonts": uniq(fonts),
            "sizes": sorted(set(sizes)), "strokes": sorted(set(strokes)),
            "background": background, "notes": notes}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    work = Path(a.work)
    brief = json.loads((work / "case_brief.json").read_text(encoding="utf-8"))
    inv = json.loads((work / "inventory.json").read_text(encoding="utf-8"))
    style = {}
    style_rel = brief["files"].get("style") or ""
    if style_rel:
        p = Path(brief["input_dir"]) / style_rel
        if p.is_file():
            try:
                style = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except Exception as e:  # noqa: BLE001
                style = {}
                print("WARNING: style.json unreadable:", e)
    if not isinstance(style, dict):
        style = {"_value": style}
    tok = tokens_from_style(style)

    # observed aggregates across figures
    obs_colors: dict[str, dict] = {}
    obs_fonts: dict[str, int] = {}
    obs_sizes: dict[str, int] = {}
    obs_strokes: dict[str, int] = {}
    for rel, f in inv.get("figures", {}).items():
        for c in f.get("colors", []):
            rec = obs_colors.setdefault(c["hex"], {"hex": c["hex"], "count": 0,
                                                   "figures": set()})
            rec["count"] += c["count"]
            rec["figures"].add(rel)
        for k, n in f.get("font_families", {}).items():
            obs_fonts[k] = obs_fonts.get(k, 0) + n
        for k, n in f.get("font_sizes", {}).items():
            obs_sizes[k] = obs_sizes.get(k, 0) + n
        for k, n in f.get("stroke_widths", {}).items():
            obs_strokes[k] = obs_strokes.get(k, 0) + n
    for rec in obs_colors.values():
        rec["figures"] = sorted(rec["figures"])

    palette = [dict(r) for r in tok["palette"]]
    palette_source = "style.json" if palette else ""
    if not palette:
        # fallback: use the first figure's colours in order of frequency, then others
        order = list(inv.get("figures", {}).keys())
        for rel in order:
            f = inv["figures"][rel]
            for c in f.get("colors", []):
                if c["hex"] not in [x["hex"] for x in palette]:
                    palette.append({"role": f"observed_{len(palette)}", "hex": c["hex"],
                                    "source_path": f"{rel}"})
        palette_source = "first_figure" if palette else "none"

    fonts = tok["fonts"]
    font_source = "style.json" if fonts else ""
    if not fonts and obs_fonts:
        fonts = [max(obs_fonts.items(), key=lambda kv: kv[1])[0]]
        font_source = "observed_mode"
    sizes = tok["sizes"]
    size_snap = bool(sizes)
    if not sizes:
        # no explicit scale: keep observed sizes, but canonicalise numeric formatting
        sizes = sorted({float(k) for k in obs_sizes}) if obs_sizes else []
    strokes = tok["strokes"]
    stroke_source = "style.json" if strokes else ""
    if not strokes and obs_strokes:
        mode = max(obs_strokes.items(), key=lambda kv: kv[1])[0]
        try:
            strokes = [float(mode)]
            stroke_source = "observed_mode"
        except ValueError:
            strokes = []
    profile = {
        "case_id": brief["case_id"],
        "style_file": style_rel,
        "palette": palette,
        "palette_hex": [x["hex"] for x in palette],
        "palette_source": palette_source,
        "color_direct_map": tok["direct"],
        "fonts": {
            "families": fonts,
            "sizes": sizes,
            "size_snap": size_snap,
            "source": font_source,
            "weight": None,
            "family_aliases": {},
        },
        "stroke_widths": strokes,
        "stroke_source": stroke_source,
        "background": tok["background"],
        "raw_style": style,
        "style_notes": tok["notes"],
        "observed": {
            "colors": {k: {"count": v["count"], "figures": v["figures"]}
                       for k, v in obs_colors.items()},
            "font_families": obs_fonts,
            "font_sizes": obs_sizes,
            "stroke_widths": obs_strokes,
        },
        "rules": {
            "color": "exact -> direct map -> nearest palette (RGB); none/url() untouched",
            "font_family": "every text element set to the first canonical family",
            "font_size": "snap to canonical sizes only when style.json defines sizes",
            "stroke_width": "snap to canonical stroke widths; stroke/paint semantics untouched",
            "text_content": "never changed except terms.csv canonical replacements",
            "geometry": "element positions/sizes/listeners preserved; only presentation attrs change",
            "assets": "see asset_mapping.json; placeholders replaced in place, missing ones reported",
        },
        "unresolved": [],
    }
    # sanity notes for the agent
    if not palette:
        profile["unresolved"].append("no colours in style.json or figures")
    if not fonts:
        profile["unresolved"].append("no font family anywhere; fonts stay as-is")
    if not style_rel:
        profile["unresolved"].append("case has no style file; palette derived from first figure")
    if not brief["files"].get("assets_map"):
        profile["unresolved"].append("no assets_map.json; asset substitution skipped")
    elif not brief["files"].get("assets"):
        profile["unresolved"].append("assets_map present but no asset files discovered")

    (work / "style_config.json").write_text(json.dumps(profile, ensure_ascii=False, indent=1),
                                            encoding="utf-8")
    if not a.quiet:
        print("palette:", ", ".join(f"{x['hex']}({x['role']})" for x in palette) or "(none)",
              f"[{palette_source}]")
        print("fonts:", fonts, f"[{font_source}]", "| sizes:", sizes,
              "| snap:", size_snap, "| strokes:", strokes, f"[{stroke_source}]")
        print("background:", profile["background"], "| direct color map:", len(profile["color_direct_map"]))
        print("unresolved:", profile["unresolved"] or "[]")
        print("wrote", work / "style_config.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
