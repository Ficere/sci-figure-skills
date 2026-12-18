#!/usr/bin/env python3
"""Inventory every figure/asset SVG: canvas, colors, fonts, sizes, strokes, labels, ids.

Usage:
    python3 scripts/svg_inventory.py --work /app/work

Reads <work>/case_brief.json, writes <work>/inventory.json and <work>/inventory.md.
All observed colors are normalised to lowercase #rrggbb; raw values are kept.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import svg_model as M  # noqa: E402

COLOR_ATTRS = ("fill", "stroke", "stop-color", "flood-color", "color", "lighting-color",
               "background-color")
COUNT_TAGS = ["rect", "circle", "ellipse", "line", "polyline", "polygon", "path", "text",
              "image", "use", "g", "tspan", "defs", "linearGradient", "radialGradient",
              "clipPath", "mask", "filter", "style", "symbol", "marker", "pattern"]


def scan_svg(path: Path) -> dict:
    root, meta = M.parse_svg(path)
    css = M.parse_css(root)
    canvas = M.canvas_size(root)
    tags: dict[str, int] = {}
    for el in root.iter():
        t = M.local(el.tag)
        tags[t] = tags.get(t, 0) + 1
    colors: dict[str, dict] = {}
    font_families: dict[str, int] = {}
    font_sizes: dict[str, int] = {}
    stroke_widths: dict[str, int] = {}
    labels = []
    ids = []
    data_attrs = {}
    features = {k: 0 for k in ("image", "use", "defs", "style", "gradient", "clipPath",
                               "mask", "filter", "foreignObject", "textPath")}
    for el in root.iter():
        t = M.local(el.tag)
        if t in ("image", "use", "defs", "style", "clipPath", "mask", "filter",
                 "foreignObject", "textPath"):
            features[t] = features.get(t, 0) + 1
        if t in ("linearGradient", "radialGradient"):
            features["gradient"] += 1
        sd = M.style_dict(el, css)
        for a in COLOR_ATTRS:
            raw = sd.get(a) if a in sd else M.get_attr(el, a)
            if raw is None:
                continue
            hx = M.normalize_color(raw)
            if not hx:
                continue
            rec = colors.setdefault(hx, {"hex": hx, "count": 0, "raws": [], "used_by": []})
            rec["count"] += 1
            if str(raw) not in rec["raws"]:
                rec["raws"].append(str(raw))
            if len(rec["used_by"]) < 8:
                rec["used_by"].append({"tag": t, "id": M.get_attr(el, "id") or "",
                                       "attr": a})
        ff = sd.get("font-family")
        if ff:
            for fam in [x.strip().strip("'\"") for x in ff.split(",") if x.strip()]:
                font_families[fam] = font_families.get(fam, 0) + 1
        if t == "text":
            fs = M.numeric(sd.get("font-size"), 14) or 14
            font_sizes[str(fs)] = font_sizes.get(str(fs), 0) + 1
            fill = M.normalize_color(sd.get("fill"))
            labels.append({
                "index": len(labels), "text": M.element_text(el),
                "x": M.numeric(M.get_attr(el, "x"), 0), "y": M.numeric(M.get_attr(el, "y"), 0),
                "font_family": ff or "", "font_size": fs, "fill": fill or "",
                "id": M.get_attr(el, "id") or "", "class": M.get_attr(el, "class") or "",
            })
        sw = M.numeric(sd.get("stroke-width"))
        if sw is None and sd.get("stroke") and M.normalize_color(sd.get("stroke")):
            sw = 1.0  # SVG default stroke-width
        if sw is not None and sd.get("stroke") and M.normalize_color(sd.get("stroke")):
            key = ("%g" % sw)
            stroke_widths[key] = stroke_widths.get(key, 0) + 1
        el_id = M.get_attr(el, "id")
        cls = M.get_attr(el, "class")
        label = M.get_attr(el, "inkscape:label") or M.get_attr(el, "aria-label")
        das = {k: v for k, v in el.attrib.items()
               if k.startswith("data-") or k.endswith("}label") or k == "role"}
        if el_id or cls or label or das:
            ids.append({"tag": t, "id": el_id or "", "class": cls or "",
                        "label": label or "", "data": das,
                        "parent": None})
        for k, v in das.items():
            data_attrs.setdefault(k, set()).add(str(v))
    # parent ids (for placeholder groups: children of a group with id/data-object)
    parents = {id(c): p for p in root.iter() for c in list(p)}

    def parent_chain(el):
        chain = []
        cur = parents.get(id(el))
        while cur is not None and cur is not root:
            chain.append(M.get_attr(cur, "id") or M.get_attr(cur, "class") or
                         M.get_attr(cur, "data-object") or "")
            cur = parents.get(id(cur))
        return [c for c in chain if c][:3]

    groups = []
    for el in root.iter():
        t = M.local(el.tag)
        if t != "g":
            continue
        gid = M.get_attr(el, "id") or M.get_attr(el, "class") or ""
        dat = {k: v for k, v in el.attrib.items() if k.startswith("data-") or k.endswith("}label")}
        if gid or dat:
            groups.append({"id": gid, "data": dat,
                           "child_tags": [M.local(c.tag) for c in list(el)][:12],
                           "children": len(list(el)),
                           "bbox": None})
    counts = {t: tags.get(t, 0) for t in COUNT_TAGS if tags.get(t, 0)}
    return {
        "path": str(path),
        "bytes": path.stat().st_size,
        "canvas": canvas,
        "tags": counts,
        "colors": sorted(colors.values(), key=lambda c: -c["count"]),
        "font_families": dict(sorted(font_families.items(), key=lambda kv: -kv[1])),
        "font_sizes": dict(sorted(font_sizes.items(), key=lambda kv: -kv[1])),
        "stroke_widths": dict(sorted(stroke_widths.items(), key=lambda kv: -kv[1])),
        "labels": labels,
        "ids": ids,
        "groups": groups,
        "data_attrs": {k: sorted(v) for k, v in data_attrs.items()},
        "features": features,
        "primitives": sum(tags.get(t, 0) for t in
                          ("rect", "circle", "ellipse", "line", "polyline", "polygon", "path")),
        "has_css": features.get("style", 0) > 0,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    work = Path(a.work)
    brief = json.loads((work / "case_brief.json").read_text(encoding="utf-8"))
    inp = Path(brief["input_dir"])
    inv = {"case_id": brief["case_id"], "figures": {}, "assets": {}}
    for rel in brief["files"]["figures"]:
        p = inp / rel
        inv["figures"][rel] = scan_svg(p)
    for rel in brief["files"]["assets"]:
        p = inp / rel
        inv["assets"][rel] = scan_svg(p)
    (work / "inventory.json").write_text(json.dumps(inv, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
    # markdown digest
    L = ["# SVG inventory", ""]
    for rel, v in inv["figures"].items():
        c = v["canvas"]
        L.append(f"## FIGURE {rel}  ({c['width']:g}×{c['height']:g}, {c['source']})")
        L.append("")
        L.append(f"- colors: " + ", ".join(f"`{x['hex']}`×{x['count']}" for x in v["colors"]))
        L.append(f"- fonts: {v['font_families']} | sizes: {v['font_sizes']} | strokes: {v['stroke_widths']}")
        L.append(f"- primitives: {v['primitives']} | tags: {v['tags']}")
        L.append(f"- features: {v['features']}")
        L.append(f"- labels ({len(v['labels'])}): " + " | ".join(
            f"`{x['text']}`" + (f" [{x['font_family']} {x['font_size']:g} {x['fill']}]" if x['fill'] else "")
            for x in v["labels"][:40]))
        if v["ids"]:
            L.append(f"- ids/classes: " + "; ".join(
                f"{x['tag']}#{x['id']}" + (f".{x['class']}" if x['class'] else "") +
                (f" data={x['data']}" if x['data'] else "") for x in v["ids"][:30]))
        L.append("")
    for rel, v in inv["assets"].items():
        c = v["canvas"]
        L.append(f"## ASSET {rel}  ({c['width']:g}×{c['height']:g}) colors: "
                 + ", ".join(x["hex"] for x in v["colors"][:6]) + f" labels: {[x['text'] for x in v['labels']][:6]}")
        L.append("")
    (work / "inventory.md").write_text("\n".join(L), encoding="utf-8")
    if not a.quiet:
        for rel, v in inv["figures"].items():
            print(f"FIGURE {rel}: {v['canvas']['width']:g}x{v['canvas']['height']:g} | colors="
                  f"{[x['hex'] for x in v['colors']]} | fonts={v['font_families']} | "
                  f"sizes={v['font_sizes']} | strokes={v['stroke_widths']} | labels={len(v['labels'])}")
        for rel, v in inv["assets"].items():
            print(f"ASSET  {rel}: {v['canvas']['width']:g}x{v['canvas']['height']:g} | "
                  f"colors={[x['hex'] for x in v['colors']][:5]} | labels={[x['text'] for x in v['labels']][:4]}")
        print("wrote", work / "inventory.json", "|", work / "inventory.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
