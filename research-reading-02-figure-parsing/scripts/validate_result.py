#!/usr/bin/env python3
"""Hard gate for reading.json (research figure/table reading).

Verifies:
- every organizer-supplied required image and table id is covered;
- image sha256 matches the input file; figure entries carry kind / axes / units /
  quantitative flag / evidence / limitations;
- numeric points carry a reading method + location; non-quantitative objects say why;
- tables reproduce the literal source (rows/cells or literal_text) without rewriting;
- claims are typed (direct_read / inferred / cannot_determine) with source-bound
  evidence; direct_read from a table must quote the literal table text; claims must
  not cite sources that do not exist; unprovided figures are listed as gaps only.

Exit 0 = PASS, 1 = FAIL.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

from srclib import jload, norm_quote, quote_in_text

KINDS = {"photograph", "schematic", "line_plot", "scatter", "bar_chart", "box_plot",
         "histogram", "spectrum", "micrograph", "map", "heatmap", "mixed", "table", "other"}
SCALES = {"linear", "log", "categorical", "other"}
READ_METHODS = {"tick_read", "pixel_calibrated", "visual_estimate", "table_literal", "computed"}
CLAIM_KINDS = {"direct_read", "inferred", "cannot_determine"}
POINT_METHODS = {"tick-read", "pixel-calibrated", "visual-estimate"}


def norm_path(s):
    s = str(s or "").strip().replace("\\", "/")
    while s.startswith("./"):
        s = s[2:]
    return s


def source_rows(tables_data, tid):
    for t in tables_data.get("tables", []):
        if t.get("table_id") == tid:
            return t
    return None


def norm_cell(c):
    return re.sub(r"\s+", " ", str(c)).strip()


def validate_result(reading, inventory, tables_data, case_json=None):
    errors, warnings = [], []
    if not isinstance(reading, dict):
        return ["reading.json must be a JSON object"], warnings

    case = case_json or {}
    if case.get("case_id") and reading.get("case_id") and str(reading["case_id"]) != str(case["case_id"]):
        errors.append(f"case_id mismatch: reading={reading['case_id']!r} case.json={case['case_id']!r}")
    if not reading.get("case_id"):
        errors.append("case_id missing in reading.json")

    scope = inventory.get("scope", {})
    req_images = [norm_path(r["file"]) for r in scope.get("required_images", [])]
    req_tables = [str(t) for t in scope.get("required_table_ids", [])]
    inv_files = {norm_path(f["path"]): f for f in inventory.get("files", [])}

    contract = case.get("output_contract") or {}
    enum = inventory.get("contract_status_enum") or []
    status = reading.get("status")
    if enum:
        if status not in enum:
            errors.append(f"status {status!r} not in output_contract enum {enum}")
    elif status not in {"answered", "partial", "insufficient_evidence", "input_error", "ok", "failed"}:
        errors.append(f"status {status!r} not recognised")
    if status in ("answered", "ok") and (not reading.get("figures") or not reading.get("tables") or not reading.get("claims")):
        errors.append("status=answered requires non-empty figures, tables and claims")

    figures = reading.get("figures")
    if not isinstance(figures, list) or not figures:
        errors.append("figures must be a non-empty list (one entry per required image)")
        figures = []
    fig_by_path = {}
    for i, f in enumerate(figures):
        tag = f"figures[{i}]"
        if not isinstance(f, dict):
            errors.append(f"{tag} must be an object")
            continue
        sid = norm_path(f.get("source_id") or f.get("file"))
        if not sid:
            errors.append(f"{tag}: source_id (relative input path of the image) required")
            continue
        if sid in fig_by_path:
            errors.append(f"{tag}: duplicate figure source_id {sid}")
        fig_by_path[sid] = f
        if sid not in inv_files:
            errors.append(f"{tag}: source_id {sid} not found in input inventory")
        else:
            want = inv_files[sid]["sha256"]
            if norm_path(f.get("sha256", "")) != want:
                errors.append(f"{tag}: sha256 does not match input file {sid} (expected {want[:16]}…)")
        kind = f.get("kind")
        if kind not in KINDS:
            errors.append(f"{tag}: kind must be one of {sorted(KINDS)}, got {kind!r}")
        if not isinstance(f.get("quantitative"), bool):
            errors.append(f"{tag}: quantitative must be true or false")
        q = f.get("quantitative")
        if not isinstance(f.get("figure_label"), str) or len(f.get("figure_label", "").strip()) < 2:
            errors.append(f"{tag}: figure_label required (e.g. 'Figure 1 panel (b)')")
        if not isinstance(f.get("qualitative_reading"), str) or len(f["qualitative_reading"].strip()) < 10:
            errors.append(f"{tag}: qualitative_reading required (>=10 chars; what the image shows / trend)")
        evs = f.get("evidence")
        if not isinstance(evs, list) or not evs:
            errors.append(f"{tag}: evidence list required (where on the image you looked)")
        else:
            for j, e in enumerate(evs):
                if not isinstance(e, dict) or not (e.get("location") or e.get("what")):
                    errors.append(f"{tag}.evidence[{j}]: needs location and what")
        if not isinstance(f.get("limitations"), list):
            errors.append(f"{tag}: limitations must be a list (may be empty)")
        if q is True:
            axes = f.get("axes")
            if not isinstance(axes, list) or not axes:
                errors.append(f"{tag}: quantitative figure needs axes[] (name/label/scale/unit)")
            else:
                for j, ax in enumerate(axes):
                    atag = f"{tag}.axes[{j}]"
                    if not isinstance(ax, dict):
                        errors.append(f"{atag}: object required")
                        continue
                    if ax.get("scale") not in SCALES:
                        errors.append(f"{atag}: scale must be one of {sorted(SCALES)}, got {ax.get('scale')!r}")
                    if not isinstance(ax.get("label"), str) or not ax.get("label").strip():
                        errors.append(f"{atag}: label required (axis title as shown)")
                    if not isinstance(ax.get("unit"), str):
                        errors.append(f"{atag}: unit string required ('' when none shown) and unit_status stated|not_stated")
                    ust = ax.get("unit_status")
                    if ust not in ("stated", "not_stated"):
                        errors.append(f"{atag}: unit_status must be stated or not_stated")
                    elif ust == "not_stated" and not (ax.get("note") or "").strip():
                        errors.append(f"{atag}: unit_status=not_stated needs a note (e.g. 'axis label has no unit')")
                    if "tick_step" in ax and ax["tick_step"] not in (None, "") and not isinstance(ax["tick_step"], (str, int, float)):
                        errors.append(f"{atag}: tick_step must be string/number if given")
            series = f.get("series")
            features = f.get("features")
            if not series and not features:
                errors.append(f"{tag}: quantitative figure needs series[] (points/trend) or features[]")
            for j, s in enumerate(series or []):
                stag = f"{tag}.series[{j}]"
                if not isinstance(s, dict) or not (s.get("name") or s.get("label")):
                    errors.append(f"{stag}: name required")
                    continue
                pts = s.get("points")
                if pts is None and s.get("trend") is None and s.get("value") is None:
                    errors.append(f"{stag}: needs points[] or trend/value")
                for k, pt in enumerate(pts or []):
                    ptag = f"{stag}.points[{k}]"
                    if not isinstance(pt, dict):
                        errors.append(f"{ptag}: object required")
                        continue
                    for coord in ("x", "y"):
                        if coord in pt and not isinstance(pt[coord], (int, float)):
                            errors.append(f"{ptag}.{coord} must be numeric (use x_min/x_max or trend for ranges)")
                    if "x" not in pt and "y" not in pt and "value" not in pt:
                        errors.append(f"{ptag}: needs numeric x/y (or value)")
                    pev = pt.get("evidence")
                    if not isinstance(pev, dict):
                        errors.append(f"{ptag}: evidence {method, location} required")
                    else:
                        if pev.get("method") not in POINT_METHODS:
                            errors.append(f"{ptag}: evidence.method must be one of {sorted(POINT_METHODS)}")
                        if not (pev.get("location") or "").strip():
                            errors.append(f"{ptag}: evidence.location required (panel/curve/pixel region)")
            for j, ft in enumerate(features or []):
                ftag = f"{tag}.features[{j}]"
                if not isinstance(ft, dict) or not (ft.get("name") or "").strip():
                    errors.append(f"{ftag}: name required")
                    continue
                if not (ft.get("value") or ft.get("description")):
                    errors.append(f"{ftag}: value or description required")
                if not isinstance(ft.get("evidence"), dict) or not (ft["evidence"].get("location") or "").strip():
                    errors.append(f"{ftag}: evidence.location required")
        elif q is False:
            if not isinstance(f.get("not_quantitative_reason"), str) or len(f["not_quantitative_reason"].strip()) < 8:
                errors.append(f"{tag}: quantitative=false needs not_quantitative_reason (e.g. photo has no axes/scale bar)")

    for sid in req_images:
        if sid not in fig_by_path:
            errors.append(f"required image not covered in figures[]: {sid}")

    tables = reading.get("tables")
    if not isinstance(tables, list) or not tables:
        errors.append("tables must be a non-empty list (one entry per required literal source table)")
        tables = []
    tab_by_id = {}
    for i, t in enumerate(tables):
        tag = f"tables[{i}]"
        if not isinstance(t, dict):
            errors.append(f"{tag} must be an object")
            continue
        tid = str(t.get("table_id", ""))
        if not tid:
            errors.append(f"{tag}: table_id required")
            continue
        if tid in tab_by_id:
            errors.append(f"{tag}: duplicate table_id {tid}")
        tab_by_id[tid] = t
        src = source_rows(tables_data, tid)
        if src is None:
            errors.append(f"{tag}: table_id {tid} is not in material JSON (do not invent tables)")
            continue
        if not src.get("found"):
            errors.append(f"{tag}: required table {tid} was not found in material JSON")
            continue
        rows = t.get("rows")
        cols = t.get("columns")
        if not isinstance(cols, list):
            errors.append(f"{tag}: columns must be a list (copy headers verbatim)")
        if not isinstance(rows, list) or not rows:
            errors.append(f"{tag}: rows must be a non-empty list of lists (literal table contents)")
        else:
            for r in rows:
                if not isinstance(r, list):
                    errors.append(f"{tag}: every row must be a list of cell strings")
                    break
        if src.get("rows"):
            src_rows = [[norm_cell(c) for c in r] for r in src["rows"]]
            if isinstance(rows, list) and rows and all(isinstance(r, list) for r in rows):
                got_rows = [[norm_cell(c) for c in r] for r in rows]
                if got_rows != src_rows:
                    errors.append(f"{tag}: rows do not reproduce the literal source table {tid} "
                                  f"(source has {len(src_rows)} rows; keep order and cell text exactly)")
            if src.get("columns") and isinstance(cols, list):
                got_cols = [norm_cell(c) for c in cols]
                want_cols = [norm_cell(c) for c in src["columns"]]
                if got_cols != want_cols:
                    errors.append(f"{tag}: columns do not match literal source headers {want_cols}")
        else:
            lit = t.get("literal_text")
            blob = src.get("flat_text", "")
            if not isinstance(lit, str) or len(lit.strip()) < 4:
                errors.append(f"{tag}: source table has no structured rows; provide literal_text copied from "
                              "materials (tables.md / tables.json flat_text)")
            elif not quote_in_text(lit, blob):
                errors.append(f"{tag}: literal_text is not a verbatim excerpt of source table {tid}")
        if not isinstance(t.get("caption_or_source", t.get("caption", "")), str):
            errors.append(f"{tag}: caption_or_source must be a string")
    for tid in req_tables:
        if tid not in tab_by_id:
            errors.append(f"required table not covered in tables[]: {tid}")

    claims = reading.get("claims")
    if not isinstance(claims, list) or not claims:
        errors.append("claims must be a non-empty list (key conclusions with kind/evidence/source/location)")
        claims = []
    seen_claims = set()
    image_paths = set(inv_files.keys())
    table_ids = set(tab_by_id.keys()) | {t["table_id"] for t in tables_data.get("tables", [])}
    for i, c in enumerate(claims):
        tag = f"claims[{i}]"
        if not isinstance(c, dict):
            errors.append(f"{tag} must be an object")
            continue
        cid = c.get("claim_id")
        if not cid:
            errors.append(f"{tag}: claim_id required")
        elif cid in seen_claims:
            errors.append(f"{tag}: duplicate claim_id {cid}")
        else:
            seen_claims.add(cid)
        if not isinstance(c.get("claim"), str) or len(c["claim"].strip()) < 8:
            errors.append(f"{tag}: claim text required (>=8 chars)")
        kind = c.get("kind")
        if kind not in CLAIM_KINDS:
            errors.append(f"{tag}: kind must be one of {sorted(CLAIM_KINDS)}, got {kind!r}")
        sid = norm_path(c.get("source_id"))
        is_image = sid in image_paths
        is_table = sid in table_ids
        if not (is_image or is_table):
            errors.append(f"{tag}: source_id {c.get('source_id')!r} is not an input image path or table id")
        if not isinstance(c.get("location"), str) or len(c.get("location", "").strip()) < 2:
            errors.append(f"{tag}: location required (panel/axis/row/column)")
        if kind == "direct_read":
            if is_table:
                src = source_rows(tables_data, sid) or {}
                q = c.get("quote")
                if not isinstance(q, str) or len(q.strip()) < 1:
                    errors.append(f"{tag}: direct_read from a table needs quote copied verbatim from the table")
                elif not quote_in_text(q, src.get("flat_text", "")):
                    errors.append(f"{tag}: quote {q!r} is not in the literal table {sid}")
                if c.get("reading_method") not in READ_METHODS:
                    errors.append(f"{tag}: reading_method required (table_literal for table reads)")
            elif is_image:
                if not isinstance(c.get("evidence"), str) or len(c["evidence"].strip()) < 4:
                    errors.append(f"{tag}: direct_read from an image needs evidence (what is visible)")
                if c.get("reading_method") not in READ_METHODS:
                    errors.append(f"{tag}: reading_method required (tick_read / pixel_calibrated / visual_estimate)")
        elif kind == "inferred":
            if not isinstance(c.get("basis"), str) or len(c["basis"].strip()) < 10:
                errors.append(f"{tag}: inferred claim needs basis (what observations support the inference)")
        elif kind == "cannot_determine":
            if not isinstance(c.get("why_not"), str) or len(c["why_not"].strip()) < 10:
                errors.append(f"{tag}: cannot_determine claim needs why_not (what is missing)")
        if kind == "direct_read" and c.get("uncertainty") is None:
            warnings.append(f"{tag}: direct_read claim has no uncertainty field (add range/± if numeric)")

    unc = reading.get("uncertainties")
    if not isinstance(unc, list):
        errors.append("uncertainties must be a list (may be empty; list missing units, unreported errors, unreadable values)")
    elif not unc:
        warnings.append("uncertainties is empty: double-check unreported axes/units/error bars")

    unp = reading.get("unprovided_figures")
    if unp is None:
        if scope.get("unprovided_objects"):
            warnings.append("scope declares unprovided objects; list them in unprovided_figures[] with reasons")
        unp = []
    if not isinstance(unp, list):
        errors.append("unprovided_figures must be a list (may be empty)")
        unp = []
    req_set = set(req_images)
    for i, u in enumerate(unp):
        tag = f"unprovided_figures[{i}]"
        if not isinstance(u, dict):
            errors.append(f"{tag}: object required")
            continue
        fig = norm_path(u.get("figure") or u.get("file") or u.get("label"))
        if not fig:
            errors.append(f"{tag}: figure label required")
            continue
        if fig in req_set:
            errors.append(f"{tag}: {fig} is a REQUIRED supplied image; it cannot be listed as unprovided")
        if not isinstance(u.get("reason"), str) or len(u["reason"].strip()) < 8:
            errors.append(f"{tag}: reason required (e.g. 'caption only; no image supplied')")
        if any(k in u for k in ("points", "axes", "series", "pixels", "values")):
            errors.append(f"{tag}: unprovided figures must not carry constructed points/axes/series")

    if isinstance(reading.get("status"), str) and reading["status"] in ("answered", "ok"):
        for sid in req_images:
            if sid not in fig_by_path:
                errors.append("status=answered but a required image is not parsed")
        for tid in req_tables:
            if tid not in tab_by_id:
                errors.append("status=answered but a required table is not parsed")
    return errors, warnings


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/work/reading.json")
    ap.add_argument("--inventory", default="/app/work/inventory.json")
    ap.add_argument("--tables", default="/app/work/tables.json")
    ap.add_argument("--case", default="/input/case.json")
    a = ap.parse_args()
    reading = jload(Path(a.result))
    if reading is None:
        raise SystemExit(f"cannot read {a.result}")
    inv = jload(Path(a.inventory)) or {}
    tabs = jload(Path(a.tables)) or {}
    case = jload(Path(a.case)) if Path(a.case).exists() else None
    errors, warnings = validate_result(reading, inv, tabs, case)
    for w in warnings:
        print("WARN", w)
    if errors:
        for e in errors:
            print("ERROR", e)
        print(f"RESULT: FAIL ({len(errors)} errors, {len(warnings)} warnings)")
        raise SystemExit(1)
    print(f"RESULT: PASS (0 errors, {len(warnings)} warnings)")


if __name__ == "__main__":
    main()
