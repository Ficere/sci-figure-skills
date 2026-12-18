#!/usr/bin/env python3
"""validate_canonical.py — content-model gate for the source-bound diagram skill.

Checks the canonical model *before* rendering:
  * graph integrity (ids, endpoints, relation types, groups, layers)
  * chart data binding (x column / series columns exist in the actual CSV)
  * provenance: every entity/relation must carry a source; a text source with a
    quote is VERIFIED only when the quote (whitespace-normalised) is found in
    the referenced input file.  A wrong quote is a hard error.

Usage:
  python3 validate_canonical.py --canonical /app/work/canonical.json --input /input \
      --out /app/work/validation.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import diagramlib as dl  # noqa: E402

ALLOWED_KINDS = {"gene", "protein", "cell", "organ", "organism", "process", "compartment",
                 "molecule", "drug", "treatment", "measurement", "timepoint", "other"}
ALLOWED_ORIENT = {"landscape", "portrait"}


def validate(canon, input_dir="/input"):
    errors = []
    warnings = []

    def err(code, where, message):
        errors.append({"code": code, "where": where, "message": message})

    def warn(code, where, message):
        warnings.append({"code": code, "where": where, "message": message})

    if not isinstance(canon, dict):
        return {"ok": False, "errors": [{"code": "E_SCHEMA", "where": "$", "message": "canonical must be a JSON object"}],
                "warnings": [], "counts": {}, "provenance": {}, "summary": "1 errors, 0 warnings"}

    layout = canon.get("layout") or {}
    if not isinstance(layout, dict):
        err("E_SCHEMA", "layout", "layout must be an object")
        layout = {}
    orient = str(layout.get("orientation") or "").lower()
    if orient and orient not in ALLOWED_ORIENT:
        err("E_LAYOUT", "layout.orientation", f"must be landscape|portrait, got {orient!r}")
    if "width" in layout:
        try:
            if int(layout["width"]) < 600:
                err("E_LAYOUT", "layout.width", "width must be >= 600")
        except Exception:
            err("E_LAYOUT", "layout.width", "width must be a number")

    entities = canon.get("entities") or []
    relations = canon.get("relations") or []
    groups = canon.get("groups") or []
    charts = canon.get("charts") or []
    if not isinstance(entities, list):
        err("E_SCHEMA", "entities", "entities must be a list")
        entities = []
    if not isinstance(relations, list):
        err("E_SCHEMA", "relations", "relations must be a list")
        relations = []
    if not isinstance(charts, list):
        err("E_SCHEMA", "charts", "charts must be a list")
        charts = []
    if not entities and not charts:
        err("E_NO_CONTENT", "$", "canonical has neither entities (schematic) nor charts (data chart)")

    ids = {}
    for i, e in enumerate(entities):
        where = f"entities[{i}]"
        if not isinstance(e, dict):
            err("E_SCHEMA", where, "entity must be an object")
            continue
        eid = e.get("id")
        if not eid or not isinstance(eid, str):
            err("E_ENTITY_ID", where, "entity.id missing/not a string")
            continue
        where = f"entity:{eid}"
        if eid in ids:
            err("E_DUP_ENTITY", where, f"duplicate entity id {eid!r}")
        ids[eid] = e
        if not str(e.get("label") or "").strip():
            err("E_ENTITY_LABEL", where, "entity.label missing (the figure must show the real scientific name)")
        kind = str(e.get("kind") or "").lower()
        if kind and kind not in ALLOWED_KINDS:
            warn("W_ENTITY_KIND", where, f"unknown kind {kind!r} (allowed: {', '.join(sorted(ALLOWED_KINDS))})")

    for r in relations:
        rs, rt_end = dl.rel_endpoints(r)
        if rs not in ids:
            err("E_REL_NODE", f"relation:{r.get('id', '?')}", f"from={rs!r} is not a declared entity id")
        if rt_end not in ids:
            err("E_REL_NODE", f"relation:{r.get('id', '?')}", f"to={rt_end!r} is not a declared entity id")
        if rs is not None and rs == rt_end:
            warn("W_REL_SELF", f"relation:{r.get('id', '?')}", "self-loop relation")
        rt = dl.norm_rel_type(r.get("type") or r.get("relation") or "")
        if rt == "other":
            warn("W_REL_TYPE", f"relation:{r.get('id', '?')}",
                 f"relation type {r.get('type')!r} not recognised; drawn as 'other'")

    seen_pairs = set()
    for r in relations:
        _rs, _rt = dl.rel_endpoints(r)
        key = (_rs, _rt, dl.norm_rel_type(r.get("type") or ""))
        if key in seen_pairs:
            warn("W_REL_DUP", f"relation:{r.get('id', '?')}", f"duplicate relation {key}")
        seen_pairs.add(key)

    for i, g in enumerate(groups):
        if not isinstance(g, dict):
            warn("W_SCHEMA", f"groups[{i}]", "group must be an object")
            continue
        for mid in g.get("members") or []:
            if mid not in ids:
                err("E_GROUP_MEMBER", f"group:{g.get('id', i)}", f"member {mid!r} is not an entity id")
        if not str(g.get("label") or "").strip():
            warn("W_GROUP_LABEL", f"group:{g.get('id', i)}", "group has no label")

    # -- provenance ---------------------------------------------------------
    provenance = {}

    def check_source(obj, where, required=True):
        src = obj.get("source") if isinstance(obj, dict) else None
        res = dl.verify_source(src, input_dir)
        provenance[where] = dict(res, where=where)
        st = res["status"]
        if st == "quote_mismatch":
            err("E_PROVENANCE_QUOTE", where, f"quote not found in {src.get('file')!r}: {str(src.get('quote'))[:90]!r}")
        elif st == "missing_file":
            err("E_PROVENANCE_FILE", where, f"source file not found: {src.get('file')!r}")
        elif st in ("missing", "unverified"):
            code = "E_PROVENANCE_MISSING" if (st == "missing" and required) else "W_PROVENANCE_UNVERIFIED"
            msg = ("no source object: add {file, quote} or {note} for gold standard / task requirement"
                   if st == "missing" else res["detail"])
            (err if code.startswith("E_") else warn)(code, where, msg)
        elif st == "note_only":
            pass  # gold standard / task requirement note — acceptable but flagged in provenance map
        return res

    for e in entities:
        if isinstance(e, dict) and e.get("id"):
            check_source(e, f"entity:{e['id']}", required=True)
    for r in relations:
        check_source(r, f"relation:{r.get('id', '?')}", required=True)
    for g in groups:
        if isinstance(g, dict):
            check_source(g, f"group:{g.get('id', '?')}", required=False)

    # -- charts -------------------------------------------------------------
    for i, ch in enumerate(charts):
        if not isinstance(ch, dict):
            err("E_SCHEMA", f"charts[{i}]", "chart must be an object")
            continue
        cid = ch.get("id") or f"chart{i + 1}"
        where = f"chart:{cid}"
        rows, src_path, load_err = dl.load_table(ch, input_dir)
        if load_err:
            err("E_CHART_DATA", where, load_err)
            continue
        if not rows:
            err("E_CHART_EMPTY", where, "data table has no rows")
            continue
        cols = list(rows[0].keys())
        x_col = ch.get("x") or ch.get("x_column") or cols[0]
        if x_col not in cols:
            err("E_CHART_X", where, f"x column {x_col!r} not in data columns {cols}")
        series = ch.get("series") or []
        if not series:
            series = [{"column": c, "label": c} for c in cols if c != x_col
                      and any(dl.to_number(r.get(c)) is not None for r in rows)]
            if not series:
                err("E_CHART_SERIES", where, "no series configured and no numeric column found")
        labels = set()
        for si, s in enumerate(series):
            col = s.get("column")
            if col not in cols:
                err("E_CHART_SERIES", where, f"series {si + 1} column {col!r} not in data columns {cols}")
                continue
            vals = [dl.to_number(r.get(col)) for r in rows]
            if all(v is None for v in vals):
                err("E_CHART_NUMERIC", where, f"series column {col!r} has no numeric values")
            lab = str(s.get("label") or col)
            if lab in labels:
                err("E_CHART_DUP_LABEL", where, f"duplicate series/legend label {lab!r} (legend must map 1:1)")
            labels.add(lab)
            if s.get("color") is not None and not dl.is_hex(s.get("color")):
                warn("W_CHART_COLOR", where, f"invalid colour {s.get('color')!r} for series {lab!r}")
            ecol = s.get("error_column") or (ch.get("error_columns") or {}).get(lab) \
                or (ch.get("error_columns") or {}).get(col)
            if ecol:
                if ecol not in cols:
                    err("E_CHART_ERROR_COL", where, f"error column {ecol!r} not in data columns")
                elif all(dl.to_number(r.get(ecol)) is None for r in rows):
                    warn("W_CHART_ERROR_COL", where, f"error column {ecol!r} has no numeric values")
        cs = ch.get("source")
        if cs is not None:
            res = check_source(ch, where, required=False)
            if res["status"] == "verified":
                pass
        if src_path:
            provenance[where + ":data"] = {"status": "bound", "resolved": src_path,
                                           "sha256": dl.file_sha256(src_path, 16),
                                           "rows": len(rows), "where": where + ":data"}

    # -- legend -------------------------------------------------------------
    for i, item in enumerate(canon.get("legend") or []):
        if not isinstance(item, dict):
            warn("W_LEGEND", f"legend[{i}]", "legend entry must be an object")
            continue
        if not str(item.get("label") or "").strip():
            warn("W_LEGEND_LABEL", f"legend[{i}]", "legend entry has no label")
        if item.get("style") and item["style"] not in ("arrow", "inhibit", "both", "dashed", "box"):
            warn("W_LEGEND_STYLE", f"legend[{i}]", f"unknown style {item['style']!r}")

    counts = {
        "entities": len(entities), "relations": len(relations), "groups": len(groups),
        "charts": len(charts), "legend": len(canon.get("legend") or []),
        "verified_sources": sum(1 for v in provenance.values() if v.get("status") == "verified"),
        "note_only_sources": sum(1 for v in provenance.values() if v.get("status") == "note_only"),
        "unverified_sources": sum(1 for v in provenance.values() if v.get("status") in ("unverified", "missing")),
    }
    return {"ok": not errors, "errors": errors, "warnings": warnings, "counts": counts,
            "provenance": provenance, "summary": f"{len(errors)} errors, {len(warnings)} warnings"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--canonical", required=True)
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    try:
        canon = json.loads(Path(args.canonical).read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"ERROR: cannot parse canonical json: {exc}")
        print("RESULT: FAIL")
        return 2
    res = validate(canon, args.input)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    for e in res["errors"]:
        print(f"ERROR [{e['code']}] {e['where']}: {e['message']}")
    for w in res["warnings"]:
        print(f"WARN  [{w['code']}] {w['where']}: {w['message']}")
    print(f"counts: {json.dumps(res['counts'], ensure_ascii=False)}")
    print(f"RESULT: {'PASS' if res['ok'] else 'FAIL'} ({res['summary']})")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
