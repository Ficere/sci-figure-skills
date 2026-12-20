#!/usr/bin/env python3
"""read_case.py - inspect /input, digest the case, preview the parsed meta.

Usage:  python3 scripts/read_case.py [--input /input] [--work /app/work]
Writes <work>/case_brief.json and prints a compact summary.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import imgio       # noqa: E402
import metaspec    # noqa: E402

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff")


def sha256(path, limit=None):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _load(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return None


def digest(input_dir):
    inp = Path(input_dir)
    files = []
    image = meta = case = None
    if inp.is_dir():
        for p in sorted(inp.rglob("*")):
            if not p.is_file():
                continue
            rel = str(p.relative_to(inp))
            rec = {"path": rel, "bytes": p.stat().st_size, "sha256": sha256(p)}
            files.append(rec)
            low = p.name.lower()
            if low.endswith(IMAGE_EXTS) and image is None:
                image = p
            if low.endswith(".json"):
                try:
                    obj = json.load(open(p, "r", encoding="utf-8-sig"))
                except Exception:
                    obj = None
                if isinstance(obj, dict):
                    keys = {str(k).lower() for k in obj}
                    if "output_contract" in keys or ("case_id" in keys and "meta" not in keys and
                                                     "series" not in keys):
                        if case is None:
                            case = p
                    if ("series" in keys or "x_axis" in keys or "xaxis" in keys or
                            "axes" in keys or "ticks" in str(obj.keys()).lower()):
                        if meta is None:
                            meta = p
                if meta is None and "meta" in low:
                    meta = p
    return files, image, meta, case


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    a = ap.parse_args()
    files, image, meta, case = digest(a.input)
    case_obj = _load(case) if case else None
    meta_obj = _load(meta) if meta else None
    if meta_obj is None and isinstance(case_obj, dict):
        for k in ("meta", "metadata", "input_meta", "chart_meta", "spec"):
            if isinstance(case_obj.get(k), dict):
                meta_obj = case_obj[k]
                break
    spec = metaspec.parse_meta(meta_obj or {}, case_obj)
    img_info = None
    if image is not None:
        try:
            r = imgio.load_image(str(image))
            img_info = {"path": image.name, "width": r.width, "height": r.height,
                        "format": r.format, "decoder": r.decoder}
        except Exception as exc:  # noqa: BLE001
            img_info = {"path": image.name, "error": str(exc)}
    brief = {
        "input_dir": str(a.input),
        "files": files,
        "image": str(image.name) if image else None,
        "meta": str(meta.name) if meta else None,
        "case_json": str(case.name) if case else None,
        "image_info": img_info,
        "case_id": spec.get("case_id"),
        "title": spec.get("title"),
        "chart_type": spec.get("chart_type"),
        "stacked": spec.get("stacked"),
        "categories": spec.get("categories"),
        "x_axis": {k: spec["x"].get(k) for k in
                   ("label", "scale", "ticks", "tick_pixels", "range", "pixel_span",
                    "categories")},
        "y_axis": {k: spec["y"].get(k) for k in
                   ("label", "scale", "ticks", "tick_pixels", "range", "pixel_span",
                    "categories")},
        "series": [{"name": s["name"], "type": s["type"], "color": s.get("color_hex")}
                   for s in spec.get("series") or []],
        "plot_bbox": spec.get("plot_bbox"),
        "legend": spec.get("legend"),
        "output_contract": spec.get("output_contract"),
        "parsed_meta_from": str(meta.name) if meta else ("case.json" if meta_obj else None),
        "warnings": spec.get("warnings"),
    }
    work = Path(a.work)
    try:
        work.mkdir(parents=True, exist_ok=True)
        (work / "case_brief.json").write_text(
            json.dumps(brief, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        print("WARN: could not write case_brief.json:", exc)
    print("input:", a.input, "| files:", len(files))
    print("image:", brief["image"], img_info)
    print("meta :", brief["meta"], "| case.json:", brief["case_json"])
    print("case_id:", brief["case_id"], "| chart_type:", brief["chart_type"],
          "| stacked:", brief["stacked"])
    print("x:", {k: brief["x_axis"][k] for k in ("label", "scale", "ticks", "range")})
    print("y:", {k: brief["y_axis"][k] for k in ("label", "scale", "ticks", "range")})
    print("series:", brief["series"])
    print("categories:", brief["categories"], "| plot_bbox:", brief["plot_bbox"])
    print("output_contract:", brief["output_contract"])
    if brief["warnings"]:
        print("warnings:", brief["warnings"])
    print("wrote", work / "case_brief.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
