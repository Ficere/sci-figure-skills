#!/usr/bin/env python3
"""Inventory /input for the figure-parsing task and resolve the supplied scope.

Reads /input/case.json (case_id, output_contract, task_instruction,
organizer_supplied_scope.required_actual_image_files / required_literal_source_table_ids),
verifies image sha256, lists material JSON files, and writes <work>/inventory.json.

Exit code 2 when a required file is missing or its sha256 mismatches (logged, not hidden).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from srclib import file_kind, jdump, sha256_file, walk_files

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".tif", ".tiff", ".bmp", ".svg"}
TABLE_HINTS = ("table", "material", "source", "tables", "data")


def find_key(obj, key):
    """Recursively find the first value for `key` (exact) in nested dict/list."""
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            r = find_key(v, key)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, key)
            if r is not None:
                return r
    return None


def find_scope(case):
    scope = find_key(case, "organizer_supplied_scope") or {}
    if not isinstance(scope, dict):
        scope = {}
    imgs = scope.get("required_actual_image_files") or find_key(case, "required_actual_image_files") or []
    tabs = scope.get("required_literal_source_table_ids") or find_key(case, "required_literal_source_table_ids") or []
    if not isinstance(imgs, list):
        imgs = []
    if not isinstance(tabs, list):
        tabs = []
    return scope, imgs, tabs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    a = ap.parse_args()
    inp, work = Path(a.input), Path(a.work)
    work.mkdir(parents=True, exist_ok=True)

    files = walk_files(inp)
    inv = {"input_dir": str(inp), "files": [], "case_json": None, "task_md": None}
    case = None
    for p in files:
        rel = p.relative_to(inp).as_posix()
        inv["files"].append({"path": rel, "kind": file_kind(p), "bytes": p.stat().st_size,
                             "sha256": sha256_file(p)})
        if rel == "case.json":
            case = json.loads(p.read_text(encoding="utf-8"))
        if rel == "task.md":
            inv["task_md"] = {"chars": len(p.read_text(encoding="utf-8", errors="replace"))}

    problems = []
    scope, req_imgs, req_tabs = ({}, [], []) if case is None else find_scope(case)
    req_imgs_norm = []
    for item in req_imgs:
        if isinstance(item, dict):
            f = item.get("file") or item.get("path")
            sha = item.get("sha256")
        else:
            f, sha = str(item), None
        if not f:
            continue
        target = inp / f
        exists = target.exists()
        actual_sha = sha256_file(target) if exists else None
        ok = exists and (not sha or sha == actual_sha)
        rec = {"file": f, "required_sha256": sha, "exists": exists,
               "actual_sha256": actual_sha, "sha_match": (sha == actual_sha) if sha else None, "ok": ok}
        req_imgs_norm.append(rec)
        if not ok:
            problems.append(f"required image missing or sha mismatch: {f} "
                            f"(exists={exists}, sha_match={rec['sha_match']})")

    req_tabs_norm = []
    for t in req_tabs:
        tid = t.get("id") if isinstance(t, dict) else str(t)
        if tid:
            req_tabs_norm.append(tid)

    material_jsons = [f["path"] for f in inv["files"]
                      if f["path"].lower().endswith(".json") and f["path"] != "case.json"]
    image_files = [f["path"] for f in inv["files"] if Path(f["path"]).suffix.lower() in IMAGE_EXT]

    inv["case_json"] = case
    if isinstance(case, dict):
        inv["case_id"] = case.get("case_id")
        inv["task_instruction"] = case.get("task_instruction")
        inv["source"] = case.get("source")
        inv["output_contract"] = case.get("output_contract")
        contract = case.get("output_contract") or {}
        inv["contract_fields"] = list(contract.keys()) if isinstance(contract, dict) else []
        inv["contract_status_enum"] = []
        if isinstance(contract, dict) and isinstance(contract.get("status"), str) and "|" in contract["status"]:
            inv["contract_status_enum"] = [s.strip() for s in contract["status"].split("|") if s.strip()]
        inv["adaptation_flags"] = case.get("adaptation_flags")
    inv["scope"] = {
        "required_images": req_imgs_norm,
        "required_table_ids": req_tabs_norm,
        "task": scope.get("task"),
        "unprovided_objects": scope.get("unprovided_objects"),
        "completion": scope.get("completion"),
        "source_fidelity": scope.get("source_fidelity"),
        "authority": scope.get("authority"),
        "actual_scientific_domain": scope.get("actual_scientific_domain"),
    }
    inv["material_jsons"] = material_jsons
    inv["image_files"] = image_files
    inv["problems"] = problems

    jdump(work / "inventory.json", inv)
    print("CASE_ID", inv.get("case_id"))
    print("CASE_KEYS", ", ".join(case.keys()) if isinstance(case, dict) else "(no case.json)")
    print("CONTRACT_FIELDS", ", ".join(inv.get("contract_fields", [])))
    if inv.get("contract_status_enum"):
        print("STATUS_ENUM", "|".join(inv["contract_status_enum"]))
    print("DOMAIN", inv["scope"].get("actual_scientific_domain") or (case or {}).get("domain"))
    if inv["scope"].get("task"):
        print("SCOPE_TASK", str(inv["scope"]["task"])[:500])
    if inv["scope"].get("unprovided_objects"):
        print("UNPROVIDED", str(inv["scope"]["unprovided_objects"])[:400])
    print("REQUIRED_IMAGES", len(req_imgs_norm))
    for r in req_imgs_norm:
        print(f"  {r['file']} ok={r['ok']} exists={r['exists']} sha_match={r['sha_match']}")
    print("REQUIRED_TABLES", ", ".join(req_tabs_norm) or "(none declared)")
    print("IMAGE_FILES", ", ".join(image_files) or "(none)")
    print("MATERIAL_JSONS", ", ".join(material_jsons) or "(none)")
    print("FILES", len(inv["files"]))
    for f in inv["files"]:
        print(f"  {f['kind']:9s} {f['bytes']:>9d} {f['path']}")
    if problems:
        print("PROBLEMS")
        for p in problems:
            print("  !", p)
    print("WROTE", work / "inventory.json")
    if problems:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
