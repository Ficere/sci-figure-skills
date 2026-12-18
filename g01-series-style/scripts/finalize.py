#!/usr/bin/env python3
"""Validate the normalised series figures, render PNG previews, assemble /app/output.

Usage:
    python3 scripts/finalize.py --work /app/work --output /app/output [--scale 2]

Checks (hard):
  E_OUTPUT_MISSING        a figure has no normalised SVG
  E_PALETTE_VIOLATION     a colour outside palette (and not a kept neutral)
  E_FONT_MISMATCH         text font-family not the canonical family
  E_SIZE_MISMATCH         font size not on the canonical scale (when style defines sizes)
  E_STROKE_MISMATCH       stroke width not on the canonical scale
  E_LABEL_LOST            an input label disappeared (after allowed terms replacements)
  E_TERM_VARIANT_LEFT     a variant from terms.csv is still present
  E_ASSET_NOT_USED        an asset from assets_map is not present in any (or its target) figure
  E_PREVIEW_FAILED        rasterisation backend failed
Warnings: W_CANVAS_CHANGED (asset strip extended canvas), W_ASSET_MISSING_FILE,
  W_NO_RASTERIZER, W_LABEL_ADDED, W_PRIMITIVE_DELTA, W_UNRESOLVED_STYLE.
Writes style_config.json, asset_mapping.json, terminology.json, figure_manifest.json,
change_log.json, validation.json, audit_report.md, result.json + copied svg/png.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import svg_model as M  # noqa: E402
import assets as A  # noqa: E402
import svg_raster  # noqa: E402
from apply_style import is_neutral, replace_color_in_value  # noqa: E402


def norm_ws(s):
    return re.sub(r"\s+", " ", s or "").strip()


def jload(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def dump(p, obj):
    Path(p).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def scan_output_svg(path):
    root, _ = M.parse_svg(path)
    css = M.parse_css(root)
    canvas = M.canvas_size(root)
    colors = {}
    fonts = {}
    sizes = {}
    strokes = {}
    labels = []
    data_assets = []
    for el in root.iter():
        tag = M.local(el.tag)
        sd = M.style_dict(el, css)
        for a in ("fill", "stroke", "stop-color", "flood-color"):
            raw = sd.get(a) if a in sd else M.get_attr(el, a)
            if raw is None:
                continue
            hx = M.normalize_color(raw)
            if hx:
                colors[hx] = colors.get(hx, 0) + 1
        ff = sd.get("font-family")
        if ff:
            for fam in [x.strip().strip("'\"") for x in ff.split(",") if x.strip()]:
                fonts[fam] = fonts.get(fam, 0) + 1
        if tag in ("text", "tspan"):
            fs = M.numeric(sd.get("font-size"))
            if fs is None and tag == "text":
                fs = 14.0
            if fs is not None:
                sizes["%g" % fs] = sizes.get("%g" % fs, 0) + 1
        sw = M.numeric(sd.get("stroke-width"))
        if sw is not None and M.normalize_color(sd.get("stroke")):
            strokes["%g" % sw] = strokes.get("%g" % sw, 0) + 1
        if tag == "text":
            labels.append(M.element_text(el))
        if tag == "g" and M.get_attr(el, "data-asset"):
            data_assets.append({"asset": M.get_attr(el, "data-asset"),
                                "object": M.get_attr(el, "data-object") or ""})
    prim = sum(1 for el in root.iter() if M.local(el.tag) in M.SHAPE_TAGS and M.local(el.tag) != "text")
    return {"canvas": canvas, "colors": colors, "fonts": fonts, "sizes": sizes,
            "strokes": strokes, "labels": labels, "assets": data_assets,
            "primitives": prim}


def apply_term_pairs(label: str, pairs: list[dict]) -> str:
    out = label
    for p in pairs:
        v, c = p["variant"], p["canonical"]
        if out.strip().casefold() == v.casefold():
            out = c
            continue
        if v.isascii():
            out = re.sub(r"(?<![A-Za-z0-9])" + re.escape(v) + r"(?![A-Za-z0-9])", c, out, flags=re.I)
        elif v in out:
            out = out.replace(v, c)
    return out


CONTRACT_HINTS = [
    (("style", "theme", "config", "token"), "style_config.json"),
    (("asset", "material", "icon", "mapping", "map"), "asset_mapping.json"),
    (("terminolog", "term", "glossary"), "terminology.json"),
    (("manifest", "change", "log", "changes"), "figure_manifest.json"),
    (("validation", "audit", "check", "quality"), "audit_report.md"),
    (("config", "report"), "style_config.json"),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--scale", type=float, default=2.0)
    ap.add_argument("--max-side", type=int, default=2400)
    ap.add_argument("--no-png", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    work = Path(a.work)
    out = Path(a.output)
    brief = jload(work / "case_brief.json")
    profile = jload(work / "style_config.json")
    inv = jload(work / "inventory.json", {})
    summary = jload(work / "apply_summary.json", {})
    if not brief or not profile:
        print("ERROR: run read_case.py, svg_inventory.py, style_profile.py, apply_style.py first")
        return 2
    inp = Path(brief["input_dir"])
    palette = set(profile.get("palette_hex") or [])
    canon_font = (profile.get("fonts") or {}).get("families") or []
    canon_font = canon_font[0] if canon_font else None
    size_set = [float(x) for x in ((profile.get("fonts") or {}).get("sizes") or [])]
    size_snap = bool((profile.get("fonts") or {}).get("size_snap")) and bool(size_set)
    stroke_set = [float(x) for x in (profile.get("stroke_widths") or [])]
    terms_summary = summary.get("terms") or {}
    pairs = terms_summary.get("pairs") or []
    previews = {}
    violations: list[dict] = []
    warnings: list[dict] = []

    def bad(code, where, msg):
        violations.append({"code": code, "where": where, "message": msg})

    def warn(code, where, msg):
        warnings.append({"code": code, "where": where, "message": msg})

    fig_names = [Path(f).stem for f in brief["files"]["figures"]]
    outputs: dict[str, dict] = {}
    prev_dir = work / "previews"
    prev_dir.mkdir(parents=True, exist_ok=True)

    for rel in brief["files"]["figures"]:
        name = Path(rel).stem
        ns = work / "normalized" / f"{name}.svg"
        if not ns.is_file():
            bad("E_OUTPUT_MISSING", name, "normalized SVG missing; run apply_style.py")
            continue
        chg = jload(work / "changes" / f"{name}.json", {}) or {}
        scan = scan_output_svg(ns)
        before = inv.get("figures", {}).get(rel, {})
        fig_errors = []
        # --- palette
        for hx, cnt in scan["colors"].items():
            if not palette:
                break
            if hx in palette:
                continue
            if is_neutral(hx) and all(M.color_distance(hx, p) > 90 for p in palette):
                continue
            fig_errors.append(("E_PALETTE_VIOLATION", f"{name}: colour {hx} x{cnt} outside palette "
                               f"{sorted(palette)}"))
        # --- fonts
        if canon_font:
            for fam, cnt in scan["fonts"].items():
                if fam != canon_font:
                    fig_errors.append(("E_FONT_MISMATCH", f"{name}: font-family {fam!r} x{cnt} != {canon_font!r}"))
        # --- sizes
        if size_snap:
            for s, cnt in scan["sizes"].items():
                if min(abs(float(s) - v) for v in size_set) > 0.01:
                    fig_errors.append(("E_SIZE_MISMATCH", f"{name}: font-size {s} x{cnt} not on {size_set}"))
        # --- strokes
        if stroke_set:
            for s, cnt in scan["strokes"].items():
                if min(abs(float(s) - v) for v in stroke_set) > 0.01:
                    fig_errors.append(("E_STROKE_MISMATCH", f"{name}: stroke-width {s} x{cnt} not on {stroke_set}"))
        # --- labels preserved
        before_labels = [x["text"] for x in before.get("labels", [])]
        after_labels = scan["labels"]
        after_set = set(after_labels)
        after_norm = {norm_ws(x): x for x in after_labels}
        for lab in before_labels:
            if lab in after_set:
                continue
            mapped = apply_term_pairs(lab, pairs) if pairs else lab
            if mapped in after_set or norm_ws(mapped) in after_norm:
                continue
            fig_errors.append(("E_LABEL_LOST", f"{name}: label {lab!r} disappeared (was {lab!r}, "
                               f"expected {mapped!r})"))
        added = [x for x in after_labels if x not in set(before_labels) and
                 not any(norm_ws(apply_term_pairs(b, pairs)) == norm_ws(x) for b in before_labels)]
        if added:
            warn("W_LABEL_ADDED", name, f"new labels (asset labels/strip): {added[:8]}")
        # --- terms variants left
        if terms_summary.get("mode") == "replace":
            joined = "\n".join(after_labels)
            for p in pairs:
                v = p["variant"]
                if v and v in joined and v not in p["canonical"]:
                    fig_errors.append(("E_TERM_VARIANT_LEFT", f"{name}: variant {v!r} still present"))
        # --- canvas
        cb, ca = before.get("canvas", {}), scan["canvas"]
        if cb and (abs(cb.get("width", 0) - ca.get("width", 0)) > 0.5 or
                   abs(cb.get("height", 0) - ca.get("height", 0)) > 0.5):
            warn("W_CANVAS_CHANGED", name, f"canvas {cb.get('width')}x{cb.get('height')} -> "
                                           f"{ca.get('width')}x{ca.get('height')} (asset strip extension)")
        if cb and ((cb.get("width", 0) > cb.get("height", 0)) != (ca.get("width", 0) > ca.get("height", 0))):
            fig_errors.append(("E_ORIENTATION_CHANGED", f"{name}: orientation changed"))
        # --- primitives
        if after_prims := abs(scan["primitives"] - before.get("primitives", 0)):
            warn("W_PRIMITIVE_DELTA", name, f"primitives {before.get('primitives',0)} -> "
                                            f"{scan['primitives']} (placeholder/asset replacement)")
        for code, msg in fig_errors:
            bad(code, name, msg)

        # --- preview
        png = prev_dir / f"{name}.png"
        if a.no_png:
            pres = {"ok": True, "backend": "skipped"}
        else:
            pres = svg_raster.rasterize(ns, png, scale=a.scale, max_side=a.max_side)
            if not pres.get("ok"):
                if "not installed" in str(pres.get("error", "")) and not shutil.which("rsvg-convert"):
                    warn("W_NO_RASTERIZER", name, str(pres.get("error")))
                    pres = {"ok": False, "backend": "none"}
                else:
                    bad("E_PREVIEW_FAILED", name, f"rasterisation failed: {pres}")
            elif pres.get("nonwhite_ratio") is not None and pres["nonwhite_ratio"] < 0.002:
                bad("E_PREVIEW_BLANK", name, f"preview looks blank (nonwhite_ratio={pres['nonwhite_ratio']})")
        previews[name] = pres
        outputs[name] = {"rel": rel, "svg": ns, "png": png if pres.get("ok") else None,
                         "changes": chg, "scan": scan, "before": before, "preview": pres}

    # --- assets coverage
    asset_entries = summary.get("asset_entries") or []
    all_assets_used: list[dict] = []
    for e in asset_entries:
        if e.get("missing"):
            warn("W_ASSET_MISSING_FILE", e.get("object", ""), f"asset file not found for {e.get('asset')}")
            continue
        total = 0
        per_fig = {}
        for name, o in outputs.items():
            inst = [x for x in o["scan"]["assets"] if x["asset"] == e["asset"] and
                    (not x["object"] or x["object"] == e["object"])]
            if inst:
                per_fig[name] = len(inst)
                total += len(inst)
        need = max(1, int(e.get("count") or 1))
        if e.get("target_figure"):
            tf = Path(e["target_figure"]).stem
            got = per_fig.get(tf, 0)
            if got < need:
                bad("E_ASSET_NOT_USED", e.get("object", ""),
                    f"asset {e['asset']} expected in {tf} (count>={need}) but found {got}")
        elif total < need:
            bad("E_ASSET_NOT_USED", e.get("object", ""),
                f"asset {e['asset']} mapped for {e.get('object')} not present in any figure (need {need})")
        all_assets_used.append({**{k: v for k, v in e.items() if not k.startswith("_")},
                                "instances_by_figure": per_fig, "total": total,
                                "satisfied": total >= need})
    for u in summary.get("asset_unplaced") or []:
        # already reported above if it is in asset_entries; keep a note
        pass
    if profile.get("unresolved"):
        for u in profile["unresolved"]:
            warn("W_UNRESOLVED_STYLE", "style_config", u)

    status = "PASS" if not violations else "FAIL"
    validation = {
        "case_id": brief["case_id"], "status": status, "generated_by": "finalize.py",
        "figures": {n: {"svg": str(o["svg"]), "png": str(o["png"]) if o["png"] else "",
                        "preview": o["preview"], "colors": sorted(o["scan"]["colors"]),
                        "fonts": o["scan"]["fonts"], "sizes": o["scan"]["sizes"],
                        "strokes": o["scan"]["strokes"], "labels": len(o["scan"]["labels"]),
                        "assets": o["scan"]["assets"]}
                    for n, o in outputs.items()},
        "style": {"palette": sorted(palette), "font": canon_font, "sizes": size_set,
                  "size_snap": size_snap, "stroke_widths": stroke_set,
                  "palette_source": profile.get("palette_source"),
                  "font_source": (profile.get("fonts") or {}).get("source")},
        "terms": {"mode": terms_summary.get("mode"), "pairs": pairs},
        "assets": all_assets_used,
        "violations": violations, "warnings": warnings,
    }
    dump(work / "validation.json", validation)

    # ---------- audit report ----------
    L = [f"# Audit report — {brief['case_id']} (G01 series figure style unification)", ""]
    L.append(f"- status: **{status}** (violations {len(violations)}, warnings {len(warnings)})")
    L.append(f"- figures: {', '.join(fig_names)}")
    L.append(f"- palette ({profile.get('palette_source')}): "
             + ", ".join(f"`{x['hex']}`" + (f"({x['role']})" if x.get('role') else '')
                         for x in profile.get("palette", [])))
    L.append(f"- canonical font: **{canon_font}** ({(profile.get('fonts') or {}).get('source')}); "
             f"size scale: {size_set or 'kept'} (snap={size_snap}); stroke widths: {stroke_set}")
    L.append(f"- terms: mode={terms_summary.get('mode')}, pairs={len(pairs)}")
    L.append("")
    L.append("## Per-figure checks")
    L.append("")
    L.append("| figure | canvas | colors | fonts | sizes | strokes | labels (before→after) | assets | preview |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for n, o in outputs.items():
        c = o["scan"]["canvas"]
        pv = o["preview"]
        L.append(f"| {n} | {c['width']:g}×{c['height']:g} | {len(o['scan']['colors'])} | "
                 f"{', '.join(o['scan']['fonts']) or '—'} | {len(o['scan']['sizes'])} | "
                 f"{', '.join(o['scan']['strokes']) or '—'} | {len(o['before'].get('labels', []))}→"
                 f"{len(o['scan']['labels'])} | {len(o['scan']['assets'])} | "
                 f"{pv.get('backend', '—')} {pv.get('size', '')} nonwhite={pv.get('nonwhite_ratio', '—')} |")
    L.append("")
    L.append("## Asset usage")
    L.append("")
    L.append("| object | asset | required | target figure | instances | satisfied |")
    L.append("|---|---|---:|---|---|---|")
    for e in all_assets_used:
        L.append(f"| {e.get('object')} | {e.get('asset')} | {e.get('count') or 1} | "
                 f"{e.get('target_figure') or 'any'} | {e.get('instances_by_figure')} | {'YES' if e.get('satisfied') else 'NO'} |")
    if not all_assets_used:
        L.append("| — | — | — | — | — | (no assets_map) |")
    L.append("")
    L.append("## Color changes")
    L.append("")
    for n, o in outputs.items():
        cm = o["changes"].get("color_map") or {}
        if cm:
            L.append(f"- {n}: " + ", ".join(f"`{k}`→`{v['to']}`×{v['count']}" for k, v in cm.items()))
    L.append("")
    if violations:
        L.append("## Violations (must fix)")
        L.append("")
        for v in violations:
            L.append(f"- **{v['code']}** @ {v['where']}: {v['message']}")
        L.append("")
    if warnings:
        L.append("## Warnings")
        L.append("")
        for w in warnings:
            L.append(f"- **{w['code']}** @ {w['where']}: {w['message']}")
        L.append("")
    (work / "audit_report.md").write_text("\n".join(L), encoding="utf-8")

    if status != "PASS":
        if not a.quiet:
            print(f"FINALIZE FAIL: {len(violations)} violations, {len(warnings)} warnings")
            for v in violations:
                print(f"  VIOLATION {v['code']} @ {v['where']}: {v['message']}")
            print("wrote", work / "validation.json", "|", work / "audit_report.md")
        return 1

    # ---------- assemble outputs ----------
    out.mkdir(parents=True, exist_ok=True)
    deliver: dict[str, str] = {}
    fig_files = []
    manifest = []
    for n, o in outputs.items():
        shutil.copyfile(o["svg"], out / f"{n}.svg")
        deliver[f"{n}.svg"] = f"统一风格后的可编辑 SVG（{o['rel']}）"
        fig_files.append(f"{n}.svg")
        png_name = ""
        if o["png"]:
            shutil.copyfile(o["png"], out / f"{n}.png")
            deliver[f"{n}.png"] = f"{n}.svg 的 PNG 预览"
            fig_files.append(f"{n}.png")
            png_name = f"{n}.png"
        manifest.append({
            "figure": n, "input": o["rel"],
            "output_svg": f"{n}.svg", "output_png": png_name,
            "canvas_before": o["before"].get("canvas"), "canvas_after": o["scan"]["canvas"],
            "palette_before": [c["hex"] for c in o["before"].get("colors", [])],
            "palette_after": sorted(o["scan"]["colors"]),
            "fonts_before": o["before"].get("font_families"), "fonts_after": o["scan"]["fonts"],
            "font_sizes_before": o["before"].get("font_sizes"), "font_sizes_after": o["scan"]["sizes"],
            "stroke_widths_before": o["before"].get("stroke_widths"),
            "stroke_widths_after": o["scan"]["strokes"],
            "labels_before": o["changes"].get("labels_before", []),
            "labels_after": o["changes"].get("labels_after", []),
            "primitives_before": o["before"].get("primitives"),
            "primitives_after": o["scan"]["primitives"],
            "preview": o["preview"],
            "sha256_svg": sha(out / f"{n}.svg"),
            "sha256_png": sha(out / png_name) if png_name else "",
        })
    # style config (reusable) — strip working-only fields, add reuse guide
    style_out = {k: v for k, v in profile.items() if k not in ("raw_style",)}
    style_out["raw_style"] = profile.get("raw_style", {})
    style_out["reuse"] = {
        "how_to_add_a_figure": "python3 scripts/upsert_figure.py --work /app/work --figure NEW.svg "
                               "--out /app/output  (uses this style_config.json + terms + assets_map)",
        "rules": profile.get("rules", {}),
        "applied_to": fig_names,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    dump(out / "style_config.json", style_out)
    deliver["style_config.json"] = "可复用样式配置（调色板/字体/字号/线宽/术语/复用规则）"
    # asset mapping (reusable)
    amap_out = {
        "case_id": brief["case_id"],
        "source_file": brief["files"].get("assets_map", ""),
        "entries": all_assets_used,
        "unplaced": [u for u in (summary.get("asset_unplaced") or [])],
        "notes": summary.get("asset_map_notes") or [],
        "how_to_reuse": "Match placeholders by object id/class/data-object/label/text; replace in place. "
                        "In upsert_figure.py the same map is applied to new figures whose placeholders "
                        "match the object; entries with target_figure stay bound to that figure.",
        "placeholder_convention_suggestion": {
            "group": '<g id="obj-<object-slug>" data-object="<object>">...</g>',
            "rect": '<rect data-object="<object>" x=".." y=".." width=".." height=".."/>',
            "label": '<text>Sample tube</text> → icon inserted above label',
        },
    }
    dump(out / "asset_mapping.json", amap_out)
    deliver["asset_mapping.json"] = "素材对应关系（对象→素材文件→使用位置/数量）与复用约定"
    # terminology
    dump(out / "terminology.json", {
        "case_id": brief["case_id"], "file": brief["files"].get("terms", ""),
        "mode": terms_summary.get("mode"), "pairs": pairs,
        "glossary": terms_summary.get("glossary", []),
        "columns": terms_summary.get("columns", []),
        "note": "mode=replace: variant→canonical text substitutions were applied to labels. "
                "mode=glossary: file kept as glossary only (no replacement).",
    })
    deliver["terminology.json"] = "术语表与应用的规范替换"
    dump(out / "figure_manifest.json", {"case_id": brief["case_id"], "figures": manifest,
                                        "output_files": fig_files})
    deliver["figure_manifest.json"] = "每张图的 before/after（canvas、颜色、字体、标签、assets、sha）"
    # change log
    per_fig_changes = {n: {k: v for k, v in o["changes"].items()
                           if k not in ("labels_before", "labels_after")}
                       for n, o in outputs.items()}
    log = {
        "case_id": brief["case_id"],
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "actions": [
            "read_case.py: discovered figures/assets/style/assets_map/terms from /input",
            "svg_inventory.py: parsed every SVG (canvas, colors, fonts, sizes, strokes, labels, ids)",
            "style_profile.py: built canonical palette/fonts/sizes/stroke widths from style.json + inventory",
            "apply_style.py: normalised presentation attributes, applied terms, replaced/inserted mapped assets",
            "finalize.py: validated palette/font/size/stroke/labels/assets, rendered PNG previews, assembled outputs",
        ],
        "style_source": brief["files"].get("style", ""),
        "per_figure": per_fig_changes,
        "terms": {k: v for k, v in terms_summary.items() if k != "glossary"},
        "asset_placements": summary.get("asset_placements"),
        "unresolved": [
            {"code": w["code"], "where": w["where"], "message": w["message"]} for w in warnings
        ],
        "notes": [
            "Only presentation attributes and placeholder-asset substitutions changed; element geometry, "
            "positions and text labels (other than terms.csv canonical forms) were not rewritten.",
            "Scientific content was not regenerated or invented: every label/number comes from the input SVG.",
        ],
    }
    dump(out / "change_log.json", log)
    deliver["change_log.json"] = "逐图修改记录与未解决项"
    shutil.copyfile(work / "audit_report.md", out / "audit_report.md")
    deliver["audit_report.md"] = "校验与覆盖报告"
    dump(out / "validation.json", validation)
    deliver["validation.json"] = "机器可读校验结果"

    # result.json
    contract = brief.get("output_contract") or {}
    attachments = jload(work / "attachments.json", {}) or {}
    result = {
        "case_id": brief["case_id"],
        "status": "ok" if status == "PASS" else "partial",
        "summary": {
            "figures": fig_names,
            "outputs": fig_files,
            "style": {"palette": sorted(palette), "font": canon_font, "sizes": size_set,
                      "size_snap": size_snap, "stroke_widths": stroke_set},
            "terms_mode": terms_summary.get("mode"),
            "assets": [{"object": e.get("object"), "asset": e.get("asset"),
                        "satisfied": e.get("satisfied"), "count": e.get("total")}
                       for e in all_assets_used],
            "previews": {n: o["preview"].get("backend") for n, o in outputs.items()},
            "validation": status,
        },
    }
    field_map = {}
    for key in contract:
        if key == "case_id":
            field_map[key] = "result.json#case_id"
            continue
        if key in attachments:
            result[key] = attachments[key]
            field_map[key] = "attachments.json"
            continue
        k = key.lower()
        if any(w in k for w in ("figure", "image", "svg", "png", "output", "deliverable", "file")):
            result[key] = fig_files
            field_map[key] = "figure files list"
            continue
        target = None
        for words, fname in CONTRACT_HINTS:
            if any(w in k for w in words):
                target = fname
                break
        target = target or "figure_manifest.json"
        result[key] = target
        field_map[key] = target
    result["deliverables"] = deliver
    result["files"] = sorted(list(deliver.keys()) + ["result.json"])
    result["output_contract"] = contract
    result["contract_field_map"] = field_map
    result["figure_manifest"] = manifest
    result["style_config"] = "style_config.json"
    result["asset_mapping"] = "asset_mapping.json"
    result["sources"] = {
        "input_figures": [{"path": f, "sha256": sha(inp / f)} for f in brief["files"]["figures"]],
        "input_assets": [{"path": a, "sha256": sha(inp / a)} for a in brief["files"]["assets"]],
        "style_file": brief["files"].get("style", ""),
        "style_sha256": sha(inp / brief["files"]["style"]) if brief["files"].get("style") and (inp / brief["files"]["style"]).is_file() else "",
        "assets_map": brief["files"].get("assets_map", ""),
        "terms": brief["files"].get("terms", ""),
    }
    result["uncertainty"] = {
        "warnings": [w["code"] for w in warnings],
        "limitations": [
            "Text label content is preserved except terms.csv canonical replacements; assets replace "
            "in-place placeholders or are appended in a labelled strip only when no placeholder exists.",
            "Builtin Pillow preview is an approximation; SVG is the editable deliverable.",
            "Style mapping: non-neutral colours map to the nearest palette colour; neutral greys/darks "
            "far from the palette are kept for legibility.",
        ],
        "unresolved": profile.get("unresolved", []),
    }
    result["validation"] = {"status": status, "violations": violations, "warnings": warnings}
    result["self_check"] = {
        "commands": [
            "python3 scripts/probe_env.py --work /app/work",
            "python3 scripts/read_case.py --input /input --work /app/work",
            "python3 scripts/svg_inventory.py --work /app/work",
            "python3 scripts/style_profile.py --work /app/work",
            "python3 scripts/apply_style.py --work /app/work",
            "python3 scripts/finalize.py --work /app/work --output /app/output",
        ],
        "validated_outputs_sha256": {n: sha(out / f"{n}.svg") for n in outputs},
    }
    dump(out / "result.json", result)

    present = [f for f in list(deliver.keys()) + ["result.json"] if (out / f).is_file()]
    missing = [f for f in list(deliver.keys()) + ["result.json"] if not (out / f).is_file()]
    keys_missing = [k for k in contract if k not in result]
    gate = not missing and not keys_missing
    if not a.quiet:
        print(f"FINALIZE {status} | assembled {len(present)} files | contract keys "
              f"{list(contract.keys())} | missing {missing} | keys_missing {keys_missing}")
        for f in sorted(out.iterdir()):
            if f.is_file():
                print(f"  {f.name}: {f.stat().st_size} bytes")
    return 0 if gate else 1


if __name__ == "__main__":
    raise SystemExit(main())
