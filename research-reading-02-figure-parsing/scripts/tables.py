#!/usr/bin/env python3
"""Find and normalize literal source tables in the input material JSON.

Reads <work>/inventory.json (material_jsons + scope.required_table_ids), searches
every material JSON for objects/keys carrying each table id, and writes:
  <work>/tables.json  per-id: found, file, json_path, columns, rows, caption, units, raw, flat_text
  <work>/tables.md    human-readable literal dump with table ids

Rules: cells are kept as literal strings exactly as in the source; rows are never
reordered or numerically rewritten. Missing required ids are reported, not invented.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from srclib import jdump, jload

ID_KEYS = ("id", "table_id", "tableId", "source_id", "sourceId", "ref", "label")
ROW_KEYS = ("rows", "data", "cells", "values", "entries", "records", "body")
COL_KEYS = ("columns", "header", "headers", "colnames", "column_names", "fields")
CAP_KEYS = ("caption", "title", "name", "description", "legend")
UNIT_KEYS = ("units", "unit", "uom")


def flat_text(obj) -> str:
    parts = []

    def walk(v):
        if isinstance(v, dict):
            for k, vv in v.items():
                walk(vv)
        elif isinstance(v, list):
            for vv in v:
                walk(vv)
        elif v is not None:
            parts.append(str(v))

    walk(obj)
    return "\n".join(parts)


def norm_rows(raw_rows):
    """Return (columns, rows) where cells are literal strings."""
    if isinstance(raw_rows, list) and raw_rows and isinstance(raw_rows[0], dict):
        cols = []
        for r in raw_rows:
            for k in r:
                if k not in cols:
                    cols.append(k)
        return cols, [[("" if r.get(c) is None else str(r.get(c))) for c in cols] for r in raw_rows]
    rows = []
    for r in raw_rows if isinstance(raw_rows, list) else []:
        if isinstance(r, (list, tuple)):
            rows.append([("" if c is None else str(c)) for c in r])
        elif isinstance(r, dict):
            rows.append([str(v) for v in r.values()])
        else:
            rows.append([str(r)])
    return [], rows


def normalize_table(tid, value, path, file_rel):
    rec = {"table_id": tid, "found": True, "file": file_rel, "json_path": path,
           "columns": [], "rows": [], "caption": None, "units": None, "raw": value}
    if isinstance(value, dict):
        cols = None
        for k in COL_KEYS:
            if isinstance(value.get(k), list):
                cols = [str(c) for c in value[k]]
                break
        raw_rows = None
        for k in ROW_KEYS:
            if isinstance(value.get(k), list):
                raw_rows = value[k]
                break
        rows_cols, rows = norm_rows(raw_rows or [])
        if isinstance(value.get("rows"), list) and isinstance(value["rows"], list) and value["rows"]:
            # rows may itself contain column names in the first row
            pass
        rec["columns"] = cols if cols is not None else rows_cols
        rec["rows"] = rows
        for k in CAP_KEYS:
            if value.get(k) is not None:
                rec["caption"] = str(value[k])
                break
        for k in UNIT_KEYS:
            if value.get(k) is not None:
                rec["units"] = value[k]
                break
        rec["notes"] = {k: v for k, v in value.items() if k not in (ROW_KEYS + COL_KEYS)}
    elif isinstance(value, list):
        rows_cols, rows = norm_rows(value)
        rec["columns"], rec["rows"] = rows_cols, rows
    else:
        rec["literal_text"] = str(value)
    rec["flat_text"] = flat_text(value)
    rec["n_rows"] = len(rec["rows"])
    return rec


def find_tables(obj, path, ids, found):
    if isinstance(obj, dict):
        matched = False
        for k, v in obj.items():
            if k in ids and k not in found:
                found[k] = normalize_table(k, v, f"{path}/{k}", "")
                matched = True
        for idk in ID_KEYS:
            v = obj.get(idk)
            if isinstance(v, str) and v in ids and v not in found:
                found[v] = normalize_table(v, obj, path, "")
                matched = True
                break
        if matched:
            return
        for k, v in obj.items():
            if k in ids:
                continue
            find_tables(v, f"{path}/{k}", ids, found)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            find_tables(v, f"{path}[{i}]", ids, found)


def all_table_like(obj, out, path=""):
    """Collect dicts that look like tables (for reporting extra available ids)."""
    if isinstance(obj, dict):
        if any(k in obj for k in ROW_KEYS) and any(isinstance(obj.get(k), list) for k in ROW_KEYS):
            tid = None
            for idk in ID_KEYS:
                if isinstance(obj.get(idk), (str, int)):
                    tid = str(obj[idk])
                    break
            out.append({"id": tid, "path": path})
        for k, v in obj.items():
            all_table_like(v, out, f"{path}/{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            all_table_like(v, out, f"{path}[{i}]")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    a = ap.parse_args()
    inp, work = Path(a.input), Path(a.work)
    inv = jload(work / "inventory.json") or {}
    ids = list(inv.get("scope", {}).get("required_table_ids", []))
    jsons = inv.get("material_jsons", [])
    found = {}
    files_tables = []
    for rel in jsons:
        p = inp / rel
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            files_tables.append({"file": rel, "error": str(e)})
            continue
        find_tables(obj, "", ids, found)
        like = []
        all_table_like(obj, like)
        files_tables.append({"file": rel, "table_like": like})
    # fill file on each found record by re-checking which file contains its id
    for tid, rec in found.items():
        for rel in jsons:
            try:
                txt = (inp / rel).read_text(encoding="utf-8")
            except Exception:
                continue
            if tid in txt:
                rec["file"] = rel
                break

    tables = []
    for tid in ids:
        if tid in found:
            tables.append(found[tid])
        else:
            tables.append({"table_id": tid, "found": False, "file": None, "columns": [], "rows": [],
                           "flat_text": "", "error": "table id not found in material JSON"})
    # extra tables available but not required (reported, not forced into output)
    extra = [dict(r, table_id=tid) for tid, r in found.items() if tid not in ids]

    jdump(work / "tables.json", {"required_ids": ids, "tables": tables, "extra_tables": extra,
                                 "files": files_tables})

    lines = ["# Literal source tables (extracted from material JSON; cells kept verbatim)", ""]
    for t in tables:
        lines.append(f"## {t['table_id']}" + ("" if t.get("found") else "  [MISSING]"))
        if not t.get("found"):
            lines.append("- NOT FOUND in material JSON; do not invent this table.")
        else:
            lines.append(f"- file: `{t.get('file')}`; json_path: `{t.get('json_path')}`")
            if t.get("caption"):
                lines.append(f"- caption/title: {t['caption']}")
            if t.get("units"):
                lines.append(f"- units: {t['units']}")
            if t.get("columns"):
                lines.append("- columns: " + " | ".join(t["columns"]))
            for i, row in enumerate(t.get("rows", [])):
                lines.append(f"- row {i + 1}: " + " | ".join(row))
            if not t.get("rows"):
                if t.get("literal_text"):
                    lines.append(f"- literal_text: {t['literal_text']}")
                if t.get("flat_text"):
                    lines.append("- literal_blob: " + t["flat_text"].replace("\n", " / "))
        lines.append("")
    (work / "tables.md").write_text("\n".join(lines), encoding="utf-8")

    print("REQUIRED_TABLES", len(ids))
    for t in tables:
        print(f"  {t['table_id']} found={t.get('found')} rows={len(t.get('rows', []))} "
              f"cols={len(t.get('columns', []))} file={t.get('file')}")
    if extra:
        print("EXTRA_TABLES", ", ".join(str(t.get('table_id')) for t in extra))
    print("WROTE", work / "tables.json", work / "tables.md")
    missing = [t["table_id"] for t in tables if not t.get("found")]
    if missing:
        print("MISSING", ", ".join(missing))


if __name__ == "__main__":
    main()
