#!/usr/bin/env python3
"""finalize.py — delivery gate and assembly for the diagram skill.

1. re-validates canonical.json (graph + provenance + data binding)
2. checks the real artifacts (SVG editable text / PNG pixels / PDF header)
3. writes changes.md (if not already written by the agent), provenance.json,
   export_report.json and result.json (case_id + every output_contract field)
4. exits 0 only when the gate passes (FINALIZE PASS)

Usage:
  python3 finalize.py --canonical /app/work/canonical.json --outdir /app/output \
      --work /app/work --input /input --prefix figure \
      [--assign key=value ...]

The contract-field mapping is heuristic; override any field with
`--assign key=value` after reading /app/work/case_inventory.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import diagramlib as dl  # noqa: E402
import validate_canonical as vc  # noqa: E402

SKILL_VERSION = "source-bound-editable-diagram/1.0.0"


def sha(path, n=None):
    return dl.file_sha256(path, n)


def find_case(case_json, work, inp):
    cands = []
    if case_json:
        cands.append(Path(case_json))
    cands += [Path(inp) / "case.json", Path(inp) / "input" / "case.json"]
    for c in cands:
        if c.exists():
            try:
                obj = json.loads(c.read_text(encoding="utf-8"))
                if isinstance(obj, dict):
                    return obj, c
            except Exception:
                pass
    inv = Path(work) / "case_inventory.json"
    if inv.exists():
        try:
            obj = json.loads(inv.read_text(encoding="utf-8"))
            if isinstance(obj, dict):
                merged = dict(obj)
                if isinstance(obj.get("output_contract"), dict) and "output_contract" not in merged:
                    merged["output_contract"] = obj["output_contract"]
                if obj.get("case_id") and "case_id" not in merged:
                    merged["case_id"] = obj["case_id"]
                return merged, inv
        except Exception:
            pass
    return {}, None


def map_contract_key(key, artifacts, canon, case_id):
    k = (key or "").strip().lower()
    if k == "case_id":
        return case_id
    if any(x in k for x in ("png", "tiff", "preview", "raster")):
        return artifacts.get("png") or artifacts.get("svg")
    if "pdf" in k:
        return artifacts.get("pdf") or artifacts.get("svg")
    if "svg" in k or "editable" in k:
        return artifacts.get("svg")
    if any(x in k for x in ("change", "log", "revision", "modif", "record")):
        return artifacts.get("changes")
    if (k in ("exports", "export", "outputs", "output", "files", "artifacts", "deliverables")
            or ("export" in k and not any(x in k for x in ("check", "report", "valid", "complian")))):
        return "; ".join(x for x in (artifacts.get("svg"), artifacts.get("png"), artifacts.get("pdf")) if x)
    if any(x in k for x in ("export", "check", "valid", "complian")):
        return artifacts.get("export_report")
    if any(x in k for x in ("provenance", "source", "evidence", "trace", "origin")):
        if "data" in k and (canon.get("charts") or []):
            return "provenance.json#charts"
        return artifacts.get("provenance")
    if any(x in k for x in ("legend", "mapping")):
        return "provenance.json#legend_mapping"
    if any(x in k for x in ("data", "table")):
        return "provenance.json#charts"
    if any(x in k for x in ("figure", "diagram", "image", "visual", "deliverable", "artifact", "output", "result")):
        return artifacts.get("svg")
    return artifacts.get("svg")


def changes_from_canon(canon, validation, report_warnings):
    ent = canon.get("entities") or []
    rel = canon.get("relations") or []
    charts = canon.get("charts") or []
    prov = validation.get("provenance", {})
    L = []
    L.append(f"# Changes & provenance — {canon.get('figure_id') or 'figure'}")
    L.append("")
    L.append("## What was produced")
    L.append(f"- Title: {canon.get('title') or '(no title supplied)'}")
    lay = canon.get("layout") or {}
    L.append(f"- Canvas/orientation: {lay.get('width', 'auto')} x {lay.get('height', 'auto')} ({lay.get('orientation', 'landscape')})")
    L.append(f"- Editable source: `figure.svg` (layered `<g>`, real `<text>`, per-entity groups `node-<id>`, `data-role` provenance hooks)")
    L.append("- Exports: `figure.png` (raster preview, 300 dpi metadata) and `figure.pdf` (vector when a converter is available, otherwise an honest raster PDF)")
    L.append("")
    L.append("## Entity provenance (each element traceable to its source)")
    L.append("| id | label | kind | source file | line | quote | verification |")
    L.append("|---|---|---|---|---:|---|---|")
    for e in ent:
        src = e.get("source") or {}
        v = prov.get(f"entity:{e.get('id')}", {})
        quote = str(src.get("quote") or src.get("note") or "").replace("|", "\\|")[:120]
        L.append(f"| {e.get('id')} | {str(e.get('label', '')).replace('|', '/')} | {e.get('kind', '')} | "
                 f"{src.get('file', '') or '(note)'} | {v.get('line') or src.get('line') or ''} | {quote} | {v.get('status', 'n/a')} |")
    L.append("")
    L.append("## Relation provenance")
    L.append("| id | source -> target | type | source file | line | quote | verification |")
    L.append("|---|---|---|---|---:|---|---|")
    for r in rel:
        src = r.get("source") or {}
        v = prov.get(f"relation:{r.get('id', '?')}", {})
        quote = str(src.get("quote") or src.get("note") or "").replace("|", "\\|")[:120]
        _rs, _rt = dl.rel_endpoints(r)
        L.append(f"| {r.get('id', '')} | {_rs} -> {_rt} | {r.get('type', '')} | "
                 f"{src.get('file', '') or '(note)'} | {v.get('line') or src.get('line') or ''} | {quote} | {v.get('status', 'n/a')} |")
    L.append("")
    if charts:
        L.append("## Charts and data binding")
        for ch in charts:
            rows, src, err = dl.load_table(ch, "/input")
            L.append(f"- `{ch.get('id')}` ({ch.get('chart_type', 'bar')}): data `{ch.get('data_file') or 'inline'}`, "
                     f"x = `{ch.get('x')}`, series = " +
                     ", ".join(f"`{s.get('column')}` -> {s.get('label') or s.get('column')}" for s in (ch.get('series') or [])) +
                     (f"; read {len(rows)} rows" if not err else f"; ERROR: {err}"))
            if ch.get("legend") is not None:
                L.append(f"  - legend: {json.dumps(ch.get('legend'), ensure_ascii=False)}")
        L.append("")
    L.append("## Legend mapping")
    if charts:
        for ch in charts:
            for s in ch.get("series") or []:
                if s.get("color"):
                    L.append(f"- {s.get('label') or s.get('column')} -> `{s.get('color')}`")
    for item in canon.get("legend") or []:
        if isinstance(item, dict):
            L.append(f"- {item.get('label')} -> type `{item.get('type', '')}`, style `{item.get('style', 'auto')}`, colour `{item.get('color', 'auto')}`")
    if not charts and not canon.get("legend"):
        L.append("- (auto legend generated from the relation types actually present)")
    L.append("")
    L.append("## Export checks")
    for w in report_warnings:
        L.append(f"- WARN: {w}")
    if not report_warnings:
        L.append("- No export warnings recorded by the renderer.")
    L.append("")
    L.append("## Limitations / uncertainty")
    notes = canon.get("notes") or []
    if notes:
        for n in notes:
            L.append(f"- {n}")
    if not notes:
        L.append("- No additional limitations were recorded; see `provenance.json` for per-element verification status.")
    L.append("- Anything not verifiable against the input is flagged `unverified` or `note_only` in `provenance.json` rather than claimed as evidence.")
    L.append("")
    return "\n".join(L) + "\n"


def check_svg(svg_path, canon, errors, warnings):
    info = {"path": svg_path.name, "bytes": svg_path.stat().st_size}
    try:
        tree = ET.parse(svg_path)
        root = tree.getroot()
    except Exception as exc:
        errors.append(f"E_GATE_SVG_PARSE: cannot parse SVG: {exc}")
        return info
    ns = "{http://www.w3.org/2000/svg}"
    texts = root.iter(ns + "text")
    roles = []
    n_text = 0
    for t in texts:
        n_text += 1
        r = t.attrib.get("data-role")
        if r:
            roles.append(r)
    info["text_elements"] = n_text
    info["layers"] = sorted({g.attrib.get("data-layer") for g in root.iter(ns + "g") if g.attrib.get("data-layer")})
    info["embedded_images"] = sum(1 for _ in root.iter(ns + "image"))
    if info["embedded_images"]:
        errors.append(f"E_GATE_RASTER_SVG: SVG embeds {info['embedded_images']} raster <image> element(s); the editable source must be vector/text, not a pasted bitmap")
    if n_text < 3:
        errors.append("E_GATE_SVG_TEXT: SVG has <3 editable <text> elements (text may have been outlined/flattened)")
    ent_roles = {r.split(":", 1)[1] for r in roles if r.startswith("entity-label:")}
    for e in canon.get("entities") or []:
        if e.get("id") and e["id"] not in ent_roles:
            errors.append(f"E_GATE_SVG_ENTITY: entity {e['id']!r} has no <text data-role='entity-label:{e['id']}'> in the SVG")
    for ch in canon.get("charts") or []:
        cid = str(ch.get("id") or "")
        if cid and not any(r == "chart-title:" + cid for r in roles):
            warnings.append(f"W_GATE_SVG_CHART: chart {cid!r} title role not found in SVG")
    info["entity_labels"] = len(ent_roles)
    info["edge_labels"] = len([r for r in roles if r.startswith("edge-label:")])
    if not info["layers"]:
        errors.append("E_GATE_SVG_LAYERS: SVG has no data-layer groups (not layered)")
    return info


def png_stats(png_path):
    info = {"path": png_path.name, "bytes": png_path.stat().st_size}
    with open(png_path, "rb") as f:
        head = f.read(8)
    info["signature_ok"] = head == b"\x89PNG\r\n\x1a\n"
    try:
        from PIL import Image
        im = Image.open(png_path)
        im.load()
        info["size"] = [im.width, im.height]
        info["mode"] = im.mode
        info["dpi"] = list(im.info.get("dpi", ()) or ())
        gray = im.convert("L")
        w, h = gray.size
        step = max(1, int((w * h / 40000) ** 0.5))
        px = gray.load()
        n = nonwhite = 0
        dark = 0
        for y in range(0, h, step):
            for x in range(0, w, step):
                v = px[x, y]
                n += 1
                if v < 245:
                    nonwhite += 1
                if v < 120:
                    dark += 1
        info["nonwhite_fraction"] = round(nonwhite / max(1, n), 4)
        info["dark_fraction"] = round(dark / max(1, n), 4)
    except Exception as exc:
        info["pil_error"] = str(exc)
    return info


def pdf_stats(pdf_path):
    info = {"path": pdf_path.name, "bytes": pdf_path.stat().st_size}
    with open(pdf_path, "rb") as f:
        data = f.read(2048)
        f.seek(0)
        full = f.read()
    info["header_ok"] = data.startswith(b"%PDF")
    info["pages"] = len(re.findall(rb"/Type\s*/Page[^s]", full))
    info["has_eof"] = b"%%EOF" in full[-2048:]
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--canonical", required=True)
    ap.add_argument("--outdir", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--prefix", default="figure")
    ap.add_argument("--case-json", default=None)
    ap.add_argument("--assign", action="append", default=[])
    args = ap.parse_args()

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    canon_path = Path(args.canonical)
    canon = json.loads(canon_path.read_text(encoding="utf-8"))
    case, case_path = find_case(args.case_json, work, args.input)
    contract = case.get("output_contract") if isinstance(case, dict) else {}
    if not isinstance(contract, dict):
        contract = {}
    case_id = case.get("case_id") if isinstance(case, dict) else None
    errors, warnings = [], []

    validation = vc.validate(canon, args.input)
    for e in validation["errors"]:
        errors.append(f"[{e['code']}] {e['where']}: {e['message']}")
    for w in validation["warnings"]:
        warnings.append(f"[{w['code']}] {w['where']}: {w['message']}")

    layout_report = {}
    lr_path = outdir / "layout_report.json"
    if not lr_path.exists():
        lr_path = work / "layout_report.json"
    if lr_path.exists():
        try:
            layout_report = json.loads(lr_path.read_text(encoding="utf-8"))
        except Exception:
            warnings.append("W_GATE_LAYOUT_REPORT: layout_report.json is not valid JSON")
    else:
        errors.append("E_GATE_LAYOUT_REPORT: layout_report.json missing (render_diagram.py must run before finalize)")

    svg_path = outdir / f"{args.prefix}.svg"
    png_path = outdir / f"{args.prefix}.png"
    pdf_path = outdir / f"{args.prefix}.pdf"
    checks = {"svg": {}, "png": {}, "pdf": {}}
    if svg_path.exists() and svg_path.stat().st_size > 0:
        checks["svg"] = check_svg(svg_path, canon, errors, warnings)
    else:
        errors.append(f"E_GATE_MISSING: {svg_path.name} missing or empty")
    if png_path.exists() and png_path.stat().st_size > 0:
        checks["png"] = png_stats(png_path)
        if not checks["png"].get("signature_ok", False):
            errors.append("E_GATE_PNG: file does not start with the PNG signature")
        if "size" in checks["png"] and checks["png"]["size"][1] <= 5:
            errors.append("E_GATE_PNG: PNG height <= 5px")
        if checks["png"].get("nonwhite_fraction", 0) < 0.002:
            errors.append("E_GATE_PNG_BLANK: PNG is blank/near-blank (nonwhite < 0.2%)")
    else:
        errors.append(f"E_GATE_MISSING: {png_path.name} missing or empty (raster preview required)")
    if pdf_path.exists() and pdf_path.stat().st_size > 0:
        checks["pdf"] = pdf_stats(pdf_path)
        if not checks["pdf"].get("header_ok"):
            errors.append("E_GATE_PDF: file is not a PDF (%PDF header missing)")
        if not checks["pdf"].get("has_eof"):
            warnings.append("W_GATE_PDF: %%EOF not found in the PDF tail (file may be truncated)")
    else:
        errors.append(f"E_GATE_MISSING: {pdf_path.name} missing or empty (PDF export required)")

    # canvas / orientation consistency
    canvas = layout_report.get("canvas")
    orientation = (canon.get("layout") or {}).get("orientation")
    if canvas and orientation in ("landscape", "portrait"):
        w, h = int(canvas[0]), int(canvas[1])
        if orientation == "portrait" and not h > w:
            errors.append(f"E_GATE_ORIENTATION: orientation=portrait but canvas {w}x{h} is not taller than wide")
        if orientation == "landscape" and not w > h:
            errors.append(f"E_GATE_ORIENTATION: orientation=landscape but canvas {w}x{h} is not wider than tall")
    if canvas and "size" in checks.get("png", {}) and checks["png"]["size"] != list(canvas):
        errors.append(f"E_GATE_PNG_SIZE: PNG size {checks['png']['size']} != layout canvas {canvas}")
    if layout_report:
        srep = (layout_report.get("layout") or {}).get("schematic") or {}
        _ids = {e.get("id") for e in (canon.get("entities") or [])}
        expected_edges = len([r for r in (canon.get("relations") or [])
                              if dl.rel_endpoints(r)[0] != dl.rel_endpoints(r)[1]
                              and dl.rel_endpoints(r)[0] in _ids and dl.rel_endpoints(r)[1] in _ids])
        if srep:
            drawn = len(srep.get("edges") or [])
            if drawn < expected_edges:
                errors.append(f"E_GATE_EDGES: renderer drew {drawn} edges but canonical has {expected_edges} valid relations")
        elif canon.get("entities"):
            errors.append("E_GATE_LAYOUT: layout_report has no schematic section despite entities")
        for ch_rep in (layout_report.get("layout") or {}).get("charts") or []:
            if ch_rep.get("error"):
                errors.append(f"E_GATE_CHART: chart {ch_rep.get('id')} failed: {ch_rep['error']}")
        warnings.extend(f"[render] {w}" for w in (layout_report.get("warnings") or []))

    # artifacts map (relative names)
    artifacts = {
        "svg": f"{args.prefix}.svg",
        "png": f"{args.prefix}.png",
        "pdf": f"{args.prefix}.pdf",
        "changes": "changes.md",
        "provenance": "provenance.json",
        "export_report": "export_report.json",
        "layout_report": "layout_report.json",
    }
    for extra in ("tiff", "eps"):
        if (outdir / f"{args.prefix}.{extra}").exists():
            artifacts[extra] = f"{args.prefix}.{extra}"

    # changes.md: keep a hand-written one if it already exists
    changes_path = outdir / "changes.md"
    if not (changes_path.exists() and changes_path.stat().st_size > 120):
        changes_path.write_text(changes_from_canon(canon, validation, layout_report.get("warnings") or []),
                                encoding="utf-8")

    # provenance.json
    elements = []
    for e in canon.get("entities") or []:
        if not isinstance(e, dict):
            continue
        elements.append({"kind": "entity", "id": e.get("id"), "label": e.get("label"),
                         "source": e.get("source"), "verification": validation["provenance"].get(f"entity:{e.get('id')}")})
    for r in canon.get("relations") or []:
        if not isinstance(r, dict):
            continue
        _rs, _rt = dl.rel_endpoints(r)
        elements.append({"kind": "relation", "id": r.get("id"), "source_entity": _rs,
                         "target_entity": _rt, "type": r.get("type"), "label": r.get("label"),
                         "source": r.get("source"), "verification": validation["provenance"].get(f"relation:{r.get('id', '?')}")})
    for g in canon.get("groups") or []:
        if not isinstance(g, dict):
            continue
        elements.append({"kind": "group", "id": g.get("id"), "label": g.get("label"),
                         "members": g.get("members"), "source": g.get("source"),
                         "verification": validation["provenance"].get(f"group:{g.get('id', '?')}")})
    chart_prov = []
    for ch in canon.get("charts") or []:
        if not isinstance(ch, dict):
            continue
        rows, src_path, err = dl.load_table(ch, args.input)
        chart_prov.append({
            "id": ch.get("id"), "chart_type": ch.get("chart_type", "bar"),
            "data_file": ch.get("data_file"), "resolved": src_path,
            "data_sha256": sha(src_path) if src_path else None, "rows": len(rows),
            "x": ch.get("x"), "series": ch.get("series"),
            "error_columns": ch.get("error_columns") or {},
            "values": next((c.get("values") for c in (layout_report.get("layout") or {}).get("charts") or []
                            if c.get("id") == (ch.get("id") or "")), None),
            "source": ch.get("source"), "error": err,
        })
        if not any(x.get("kind") == "chart" and x.get("id") == ch.get("id") for x in elements):
            elements.append({"kind": "chart", "id": ch.get("id"), "source": ch.get("source"),
                             "verification": validation["provenance"].get(f"chart:{ch.get('id')}")})
    legend_mapping = []
    for ch in canon.get("charts") or []:
        for s in ch.get("series") or []:
            legend_mapping.append({"chart": ch.get("id"), "label": s.get("label") or s.get("column"),
                                   "column": s.get("column"), "color": s.get("color")})
    for item in canon.get("legend") or []:
        if isinstance(item, dict):
            legend_mapping.append({"kind": "relation", "label": item.get("label"),
                                   "type": item.get("type"), "style": item.get("style"),
                                   "color": item.get("color")})

    provenance = {
        "figure_id": canon.get("figure_id"),
        "case_id": case_id,
        "skill": SKILL_VERSION,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "canonical_sha256": sha(canon_path),
        "canonical_file": canon_path.name,
        "input_dir": str(args.input),
        "input_files": {},
        "elements": elements,
        "charts": chart_prov,
        "legend_mapping": legend_mapping,
        "verification_summary": validation.get("counts"),
        "uncertainty": ([str(n) for n in canon.get("notes") or []] +
                        [f"{w}" for w in validation.get("warnings", [])]),
        "unresolved": [],
    }
    if not provenance["input_files"]:
        inv = work / "case_inventory.json"
        if inv.exists():
            try:
                inv_obj = json.loads(inv.read_text(encoding="utf-8"))
                provenance["input_files"] = {f["path"]: {"bytes": f["bytes"], "sha256": f["sha256"]}
                                             for f in inv_obj.get("files", [])}
            except Exception:
                pass

    # export_report.json
    export_report = {
        "figure_id": canon.get("figure_id"),
        "canvas": canvas,
        "orientation": layout_report.get("orientation") or orientation,
        "fonts": layout_report.get("fonts"),
        "raster": layout_report.get("raster"),
        "pdf": {"method": checks.get("pdf", {}).get("method") or
                ((layout_report.get("artifacts") or {}).get("pdf") or {}).get("method"),
                "vector": "vector" in str(checks.get("pdf", {}).get("method") or
                                          ((layout_report.get("artifacts") or {}).get("pdf") or {}).get("method") or ""),
                "pages": checks.get("pdf", {}).get("pages")},
        "checks": checks,
        "svg_editable": bool(checks.get("svg", {}).get("text_elements")) and not checks.get("svg", {}).get("embedded_images"),
        "validation": {k: validation.get(k) for k in ("ok", "summary", "counts")},
        "warnings": warnings,
        "errors": errors,
        "gate": "PASS" if not errors else "FAIL",
    }

    # result.json
    final_dir = Path(args.outdir)
    status = "completed" if not errors else "incomplete"
    result = {"case_id": case_id, "status": status}
    assigns = {}
    for a in args.assign:
        if "=" in a:
            k, v = a.split("=", 1)
            assigns[k.strip()] = v.strip()
    for key in contract.keys():
        if key == "case_id":
            result["case_id"] = case_id
            continue
        result[key] = assigns.get(key) or map_contract_key(key, artifacts, canon, case_id)
    for key, val in assigns.items():
        result[key] = val

    out_contract = {
        "case_id": case_id,
        "figure_id": canon.get("figure_id"),
        "title": canon.get("title"),
        "deliverables": artifacts,
        "absolute_paths": {k: str(final_dir / v) for k, v in artifacts.items()},
        "figures": ([{"panel": str(canon.get("subfigure") or "A"), "kind": "schematic",
                      "entities": len(canon.get("entities") or []),
                      "relations": len(canon.get("relations") or [])}] if canon.get("entities") else []) +
                   ([{"panel": str(ch_rep.get("panel")), "kind": "chart", "id": ch_rep.get("id"),
                      "rows": ch_rep.get("rows")} for ch_rep in (layout_report.get("layout") or {}).get("charts") or []]),
        "checks": {
            "canonical_valid": validation.get("ok"),
            "svg_editable": export_report["svg_editable"],
            "svg_text_elements": checks.get("svg", {}).get("text_elements"),
            "svg_embedded_images": checks.get("svg", {}).get("embedded_images"),
            "png_nonwhite_fraction": checks.get("png", {}).get("nonwhite_fraction"),
            "png_size": checks.get("png", {}).get("size"),
            "pdf_vector": export_report["pdf"].get("vector"),
            "pdf_method": export_report["pdf"].get("method"),
            "gate": export_report["gate"],
        },
        "legend_mapping": legend_mapping,
        "sources": [{"id": el.get("id"), "kind": el.get("kind"),
                     "source": el.get("source"),
                     "verification": (el.get("verification") or {}).get("status")}
                    for el in elements],
        "uncertainty": provenance["uncertainty"],
        "change_records": [{"file": "changes.md",
                            "summary": "Generated from canonical provenance; lists every entity/relation source and export checks."}],
        "notes": [str(n) for n in canon.get("notes") or []],
        "warnings": warnings,
        "errors": errors,
        "generated_at": provenance["generated_at"],
    }
    result.update(out_contract)

    (outdir / "provenance.json").write_text(json.dumps(provenance, ensure_ascii=False, indent=2), encoding="utf-8")
    (outdir / "export_report.json").write_text(json.dumps(export_report, ensure_ascii=False, indent=2), encoding="utf-8")
    (outdir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"figure: {canon.get('figure_id')} | status={status} | gate={export_report['gate']}")
    for k, v in artifacts.items():
        p = outdir / v
        if p.exists():
            print(f"  {k:14s} {v:20s} {p.stat().st_size:>9d} B")
    for w in warnings:
        print("WARN:", w)
    for e in errors:
        print("ERROR:", e)
    print(f"FINALIZE {'PASS' if not errors else 'FAIL'} "
          f"(entities={len(canon.get('entities') or [])}, relations={len(canon.get('relations') or [])}, "
          f"charts={len(canon.get('charts') or [])}, errors={len(errors)}, warnings={len(warnings)})")
    return 0 if not errors else 2


if __name__ == "__main__":
    sys.exit(main())
