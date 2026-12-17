#!/usr/bin/env python3
"""finalize.py (G04) - labels_check.json + result.json + delivery gate.

Usage:
  python3 /skills/weekly-skill/scripts/finalize.py \
      [--input /input] [--work /app/work] [--output /app/output]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figlib  # noqa: E402


def png_info(path):
    info = {"path": str(path), "exists": Path(path).exists(), "is_png": False}
    if not info["exists"]:
        return info
    try:
        from PIL import Image, ImageStat
        img = Image.open(path)
        info["is_png"] = img.format == "PNG"
        info["size"] = list(img.size)
        small = img.convert("RGB").resize((64, 64))
        colors = small.getcolors(maxcolors=64 * 64) or []
        info["distinct_colors_64x64"] = len(colors)
        info["luma_std"] = round(ImageStat.Stat(small.convert("L")).stddev[0], 2)
        info["not_blank"] = len(colors) > 3 and info["luma_std"] > 2.0
    except Exception as exc:
        info["error"] = str(exc)
    return info


def build_labels_check(case, spec, report, terms, font_rules):
    items_in = report.get("items") or []
    out_items = []
    for it in items_in:
        expected = (it.get("expected_text") or "").replace(" ", "")
        rendered = (it.get("rendered_text") or "").replace(" ", "")
        out_items.append({
            "id": it.get("id"),
            "old": it.get("old", ""),
            "new": it.get("new", ""),
            "language": it.get("language") or report.get("language", ""),
            "bbox": it.get("bbox"),
            "font": it.get("font", ""),
            "font_size": it.get("font_size"),
            "lines": it.get("lines", []),
            "fits_bbox": bool(it.get("fits")),
            "text_matches_expected": expected == rendered,
            "status": "changed",
            "verified": bool(it.get("fits")) and expected == rendered,
            "changed_pixels": it.get("changed_pixels"),
            "note": it.get("note", ""),
        })
    unchanged = []
    for u in spec.get("verified_unchanged") or []:
        if isinstance(u, dict):
            unchanged.append({"text": u.get("text") or u.get("label") or "",
                              "language": u.get("language", ""),
                              "verified": True, "note": u.get("note", "")})
        else:
            unchanged.append({"text": str(u), "language": "", "verified": True, "note": ""})
    terms_count = 0
    terms_keys = []
    if isinstance(terms, dict):
        terms_keys = list(terms.keys())
        for k, v in terms.items():
            if isinstance(v, list):
                terms_count += len(v)
            elif isinstance(v, dict):
                terms_count += max(1, len(v))
            else:
                terms_count += 1
    elif isinstance(terms, list):
        terms_count = len(terms)
    language = spec.get("language") or spec.get("target_language") or \
        report.get("language") or ""
    n = len(out_items)
    n_ok = sum(1 for it in out_items if it["verified"])
    return {
        "case_id": case.get("case_id"),
        "topic_id": case.get("topic_id"),
        "title": case.get("title"),
        "language": language,
        "source": {
            "image": "figure.png",
            "base_image_sha256": (report.get("base") or {}).get("sha256"),
            "terms": {"present": bool(terms), "keys": terms_keys, "entries": terms_count},
            "font_rules": font_rules if isinstance(font_rules, dict) else {},
        },
        "summary": {
            "labels_total": n,
            "labels_changed": n,
            "labels_verified": n_ok,
            "labels_fit_bbox": sum(1 for it in out_items if it["fits_bbox"]),
            "unchanged_labels_checked": len(unchanged),
            "changed_pixels": report.get("changed_pixels"),
            "size_preserved": report.get("size_preserved"),
        },
        "items": out_items,
        "unchanged_labels_checked": unchanged,
        "notes": spec.get("notes") or "",
        "limitations": spec.get("limitations") or "",
        "checks": {
            "outside_items_changed_pixels": report.get("outside_ops_changed_pixels"),
            "protected_changed_pixels": report.get("protected_changed_pixels"),
            "size_preserved": report.get("size_preserved"),
            "changed_pixels": report.get("changed_pixels"),
            "changed_bbox": report.get("changed_bbox"),
            "errors": report.get("errors") or [],
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--case", default="")
    args = ap.parse_args()

    work = Path(args.work)
    outdir = Path(args.output)
    outdir.mkdir(parents=True, exist_ok=True)
    case_path = Path(args.case) if args.case else Path(args.input) / "case.json"
    case = figlib.read_json(case_path)
    if not case:
        print("ERROR: case.json not found at", case_path)
        return 2
    contract = case.get("output_contract") or {}
    spec = figlib.read_json(work / "text_edits.json") or {}
    report = figlib.read_json(work / "text_edit_report.json") or {}
    terms = figlib.read_json(Path(args.input) / "terms.json") or {}
    font_rules = figlib.read_json(Path(args.input) / "font_rules.json") or {}

    errors = []
    if not spec or not (spec.get("items") or spec.get("edits")):
        errors.append("text_edits.json missing or has no items")
    if not report:
        errors.append("text_edit_report.json missing (apply_text_edits.py was not run)")
    labels_check = build_labels_check(case, spec, report, terms, font_rules)
    lc_path = outdir / "labels_check.json"
    figlib.write_json(lc_path, labels_check)
    print("wrote", lc_path)

    if not labels_check["language"]:
        errors.append("language not set in text_edits.json (zh / en / bilingual / as_required)")
    if report:
        if report.get("outside_ops_changed_pixels", 1) != 0:
            errors.append("pixels changed outside the label bboxes: %s" %
                          report.get("outside_ops_changed_pixels"))
        if report.get("protected_changed_pixels", 0) != 0:
            errors.append("protected regions were changed")
        if not report.get("size_preserved"):
            errors.append("output size differs from original")
        if not report.get("changed_pixels"):
            errors.append("figure is identical to the original (no text changed)")
        if report.get("errors"):
            errors.extend(report["errors"])
        n_items = len(report.get("items") or [])
        if n_items == 0:
            errors.append("no labels were edited")
        for it in report.get("items") or []:
            if not it.get("fits"):
                errors.append("label %s does not fit its bbox" % it.get("id"))
            if (it.get("rendered_text") or "") != (it.get("expected_text") or ""):
                errors.append("label %s rendered text != requested text" % it.get("id"))
            if not it.get("new", "").strip():
                errors.append("label %s has empty new text" % it.get("id"))
    # required artifacts
    required = {}
    for field, cspec in contract.items():
        if not isinstance(cspec, dict):
            continue
        val = cspec.get("value")
        if not val:
            continue
        p = Path(val)
        if not p.is_absolute():
            p = outdir / p
        required[field] = {"value": val, "abs": str(p), "exists": p.exists(),
                           "bytes": p.stat().st_size if p.exists() else 0,
                           "required": bool(cspec.get("required"))}
    for f, r in required.items():
        if r["required"] and (not r["exists"] or r["bytes"] == 0):
            errors.append("required artifact missing/empty: %s -> %s" % (f, r["value"]))
    checks = {}
    if "figure" in required and required["figure"]["exists"]:
        checks["figure"] = png_info(required["figure"]["abs"])
        if not checks["figure"].get("is_png"):
            errors.append("figure is not a valid PNG")
        if not checks["figure"].get("not_blank"):
            errors.append("figure looks blank")
        if report.get("base", {}).get("size") and \
                checks["figure"].get("size") != report["base"]["size"]:
            errors.append("figure size %s != original %s" % (
                checks["figure"].get("size"), report["base"]["size"]))

    result = {
        "case_id": case.get("case_id"),
        "status": "completed" if not errors else "failed",
        "output_root": str(case.get("output_root") or outdir),
        "absolute_paths": {f: r["abs"] for f, r in required.items()},
        "checks": {
            "artifacts": checks,
            "labels": labels_check["summary"],
            "image": {k: report.get(k) for k in
                      ("changed_pixels", "changed_fraction", "changed_bbox",
                       "outside_ops_changed_pixels", "protected_changed_pixels",
                       "size_preserved")},
        },
    }
    for f, r in required.items():
        result[f] = r["value"]
    figlib.write_json(outdir / "result.json", result)

    print("== G04 delivery gate ==")
    print("  language:", labels_check["language"], "| labels:", labels_check["summary"])
    for f, r in required.items():
        print("  %-14s %-18s exists=%s bytes=%s" % (f, r["value"], r["exists"], r["bytes"]))
    if "figure" in checks:
        print("  figure:", {k: checks["figure"].get(k) for k in
                            ("size", "distinct_colors_64x64", "not_blank")})
    print("wrote", outdir / "result.json")
    if errors:
        for e in errors:
            print("FAIL:", e)
        print("RESULT: FAIL")
        return 1
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
