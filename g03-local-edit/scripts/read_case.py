#!/usr/bin/env python3
"""read_case.py - inspect the runtime case input and build a digest.

Usage:
  python3 /skills/weekly-skill/scripts/read_case.py \
      [--input /input] [--work /app/work] [--suggest-canonical]

Outputs <work>/case_digest.json (all input files, sha256, JSON summaries)
and optionally <work>/canonical.suggested.json (heuristic relation model that
MUST be reviewed by the agent before drawing).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figlib  # noqa: E402

# heuristic key sets used to recognise a relation table
SRC_KEYS = ("source", "from", "src", "start", "tail", "subject", "parent",
            "antecedent", "upstream", "a", "u")
TGT_KEYS = ("target", "to", "dst", "dest", "end", "head", "object", "child",
            "consequent", "downstream", "b", "v")
LABEL_KEYS = ("label", "name", "title", "text", "label_en", "label_zh", "caption")
EDGE_LABEL_KEYS = ("label", "meaning", "relation", "relation_type", "type",
                   "description", "effect", "action", "semantics", "note")
ID_KEYS = ("id", "node_id", "key", "uid", "name")
NODE_LABEL_KEYS = ("label", "name", "title", "text", "label_en", "label_zh",
                   "display", "caption")


def summarize(obj, depth=0):
    if depth > 2:
        return type(obj).__name__
    if isinstance(obj, dict):
        return {k: summarize(v, depth + 1) for k, v in list(obj.items())[:40]}
    if isinstance(obj, list):
        return "list[%d] of %s" % (len(obj), type(obj[0]).__name__ if obj else "any")
    if isinstance(obj, str):
        return obj[:120] + ("..." if len(obj) > 120 else "")
    return obj


def looks_like_edge_list(value):
    if not isinstance(value, list) or not value or not all(isinstance(v, dict) for v in value):
        return False
    for v in value[:20]:
        keys = {str(k).lower() for k in v}
        if not (keys & set(SRC_KEYS) and keys & set(TGT_KEYS)):
            return False
    return True


def walk(obj, path="", found=None):
    if found is None:
        found = {"edges": [], "nodes": []}
    if isinstance(obj, dict):
        for k, v in obj.items():
            walk(v, path + "/" + str(k), found)
    elif isinstance(obj, list):
        if looks_like_edge_list(obj):
            found["edges"].append((path, obj))
        else:
            for i, v in enumerate(obj):
                walk(v, path + "/[%d]" % i, found)
    return found


def pick(d, keys, default=None):
    lower = {str(k).lower(): k for k in d}
    for k in keys:
        if k in lower:
            return d[lower[k]]
    return default


def style_from(text, default="arrow"):
    s = str(text or "").lower()
    if any(w in s for w in ("inhibit", "suppress", "repress", "block", "antagon",
                            "抑制", "阻断", "下调", "负调控")):
        return "inhibit"
    if any(w in s for w in ("dashed", "indirect", "putative", "虚线", "间接")):
        return "dashed"
    if any(w in s for w in ("bidirect", "reversible", "both", "双向", "互作", "相互")):
        return "both"
    if any(w in s for w in ("bind", "interact", "associat", "结合", "互作", "作用")):
        return "arrow"
    return default


def suggest_canonical(case, json_inputs, capability):
    found = {"edges": [], "nodes": []}
    for name, data in json_inputs.items():
        walk(data, "/" + name, found)
    if not found["edges"]:
        return None

    # collect node records from lists/dicts that are not edge tables
    node_labels = {}
    node_order = []

    def harvest_nodes(obj, path=""):
        if isinstance(obj, dict):
            keys = {str(k).lower(): k for k in obj}
            idk = next((keys[k] for k in ("id", "node_id", "key", "uid") if k in keys), None)
            labk = next((keys[k] for k in ("label", "name", "title", "text", "label_en",
                                           "label_zh", "display", "caption") if k in keys), None)
            if idk is not None and labk is not None and isinstance(obj.get(idk), str) \
                    and isinstance(obj.get(labk), str):
                nid, lab = obj[idk], obj[labk]
                if nid not in node_labels and len(lab) < 160:
                    node_labels[nid] = lab
                    node_order.append(nid)
                return
            # dict id -> label
            if obj and all(isinstance(v, str) for v in obj.values()) and \
                    any(isinstance(k, str) and re.match(r"^[A-Za-z_][\w\-]*$", k) for k in obj):
                for k, v in obj.items():
                    if k not in node_labels and len(v) < 120:
                        node_labels[k] = v
                        node_order.append(k)
                return
            for k, v in obj.items():
                harvest_nodes(v, path + "/" + str(k))
        elif isinstance(obj, list):
            for v in obj:
                harvest_nodes(v, path)

    for name, data in json_inputs.items():
        harvest_nodes(data, "/" + name)

    edges_raw = found["edges"][0][1]
    edges = []
    ids = []
    for i, e in enumerate(edges_raw):
        src = pick(e, SRC_KEYS)
        tgt = pick(e, TGT_KEYS)
        if isinstance(src, dict):
            src = pick(src, ID_KEYS + LABEL_KEYS) or json.dumps(src, ensure_ascii=False)
        if isinstance(tgt, dict):
            tgt = pick(tgt, ID_KEYS + LABEL_KEYS) or json.dumps(tgt, ensure_ascii=False)
        if src is None or tgt is None:
            continue
        src, tgt = str(src), str(tgt)
        for x in (src, tgt):
            if x not in ids:
                ids.append(x)
        label = pick(e, EDGE_LABEL_KEYS)
        dir_field = pick(e, ("direction", "bidirectional", "directed", "arrow"))
        style = pick(e, ("style", "line_style", "arrow_style", "relation_style",
                         "relation_type", "type"))
        st = style_from(style or dir_field or label or "", "arrow")
        if isinstance(dir_field, bool) and dir_field is True:
            st = "both"
        if isinstance(dir_field, str) and dir_field.lower() in ("both", "two-way", "bidirectional"):
            st = "both"
        edges.append({"source": src, "target": tgt,
                      "label": "" if label is None else str(label),
                      "style": style if style else st})

    nodes = []
    for x in ids:
        nodes.append({"id": x, "label": node_labels.get(x, x)})

    orientation = None
    for blob in (capability, {k: v for k, v in case.items() if k not in ("input_files",)}):
        text = json.dumps(blob, ensure_ascii=False).lower()
        if any(w in text for w in ("portrait", "vertical", "竖版", "竖排")):
            orientation = "portrait"
        elif any(w in text for w in ("landscape", "horizontal", "横版", "横排")):
            orientation = "landscape"

    return {
        "schema": "sci-fig-canonical-v1",
        "case_id": case.get("case_id", ""),
        "title": case.get("title", ""),
        "layout": {"orientation": orientation or "", "max_dimension_px": 2400},
        "nodes": nodes,
        "edges": edges,
        "_suggested_from": [f[0] for f in found["edges"]],
        "_warnings": [
            "Heuristic extraction only. Verify every node label and edge against "
            "the original image and the task text; fill in missing labels and "
            "set layout.orientation from the case requirement.",
        ],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--case", default="")
    ap.add_argument("--suggest-canonical", action="store_true")
    args = ap.parse_args()

    inp = Path(args.input)
    case_path = Path(args.case) if args.case else inp / "case.json"
    if not case_path.exists():
        for cand in (inp / "case" / "case.json", Path("/app/input/case.json")):
            if cand.exists():
                case_path = cand
                break
    case = figlib.read_json(case_path)
    if not case:
        print("ERROR: cannot find or parse case.json", file=sys.stderr)
        return 2

    digest = {
        "case_file": str(case_path),
        "case_id": case.get("case_id"),
        "topic_id": case.get("topic_id"),
        "title": case.get("title"),
        "source_type": case.get("source_type"),
        "task_file": case.get("task_file"),
        "output_contract": case.get("output_contract"),
        "output_root": case.get("output_root", "/app/output"),
        "capability_scope": case.get("capability_scope"),
        "input_files": [],
        "json_inputs": {},
    }

    json_inputs = {}
    for item in case.get("input_files", []) or []:
        p = Path(item.get("path", ""))
        if not p.is_absolute():
            p = inp / p
        rec = {"path": item.get("path"), "abs": str(p), "exists": p.exists(),
               "declared_sha256": item.get("sha256"), "declared_bytes": item.get("bytes")}
        if p.exists():
            rec["bytes"] = p.stat().st_size
            rec["sha256"] = figlib.sha256_file(p)
            rec["sha_ok"] = (not item.get("sha256")) or rec["sha256"] == item.get("sha256")
            rec["bytes_ok"] = (not item.get("bytes")) or rec["bytes"] == item.get("bytes")
            if p.suffix.lower() == ".json":
                try:
                    data = figlib.read_json(p)
                    json_inputs[p.name] = data
                    rec["json_summary"] = summarize(data)
                except Exception as exc:
                    rec["json_error"] = str(exc)
        digest["input_files"].append(rec)

    # bare json files that are present in /input but not listed
    if inp.is_dir():
        listed = {Path(r["path"]).name for r in digest["input_files"]}
        for p in sorted(inp.glob("*.json")):
            if p.name not in listed and p.name != case_path.name:
                try:
                    data = figlib.read_json(p)
                    json_inputs[p.name] = data
                    digest["json_inputs"].setdefault(p.name, {})["unlisted"] = True
                    digest["json_inputs"][p.name]["summary"] = summarize(data)
                except Exception:
                    pass
    for name, data in json_inputs.items():
        digest["json_inputs"].setdefault(name, {})["summary"] = summarize(data)

    task_md = Path(case.get("task_file") or (inp / "task.md"))
    if not task_md.exists():
        task_md = inp / "task.md"
    digest["task_md"] = {"path": str(task_md), "exists": task_md.exists(),
                         "bytes": task_md.stat().st_size if task_md.exists() else 0}

    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    figlib.write_json(work / "case_digest.json", digest)

    capability = json_inputs.get("capability_scope.json", {})
    print("case_id      :", digest["case_id"], "| topic:", digest["topic_id"])
    print("title        :", digest["title"])
    print("output_root  :", digest["output_root"])
    print("contract     :", json.dumps(digest["output_contract"], ensure_ascii=False))
    print("inputs       :")
    for r in digest["input_files"]:
        print("  %-28s %s bytes=%s sha_ok=%s" % (
            r["path"], "OK" if r["exists"] else "MISSING", r.get("bytes"),
            r.get("sha_ok")))
    print("json keys    :")
    for name, data in json_inputs.items():
        keys = list(data.keys()) if isinstance(data, dict) else type(data).__name__
        print("  %-24s %s" % (name, keys))
    if capability:
        print("capability   :", json.dumps(capability, ensure_ascii=False)[:1200])
    if digest["task_md"]["exists"]:
        text = task_md.read_text(encoding="utf-8", errors="replace")
        print("--- task.md (first 2500 chars) ---")
        print(text[:2500])
        if len(text) > 2500:
            print("... [%d chars total, read the full file]" % len(text))

    if args.suggest_canonical:
        sugg = suggest_canonical(case, json_inputs, capability)
        if sugg:
            out = work / "canonical.suggested.json"
            figlib.write_json(out, sugg)
            print("wrote", out, "nodes=%d edges=%d" % (len(sugg["nodes"]), len(sugg["edges"])))
            print("NOTE: heuristic suggestion - review every label/edge before drawing.")
        else:
            print("no relation table auto-detected; author canonical.json manually.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
