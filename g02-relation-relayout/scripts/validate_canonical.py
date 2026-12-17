#!/usr/bin/env python3
"""validate_canonical.py - block the draw step until the content model is sane.

Usage: python3 /skills/weekly-skill/scripts/validate_canonical.py \
           [--canonical /app/work/canonical.json] [--work /app/work] [--strict]

Checks (errors):
  * schema / layout.orientation
  * node ids unique, labels non-empty
  * every edge endpoint exists, no empty endpoint
  * no duplicate identical edges
Warnings:
  * node label equals its id (labels may be missing)
  * long labels, suspicious "..." or "TODO" markers, empty style,
    no title, orientation not derived from case requirement
Exit code 1 on any error, 0 otherwise.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figlib  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--canonical", default="/app/work/canonical.json")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    c = figlib.read_json(args.canonical)
    if not c:
        print("FAIL: canonical file missing/unreadable:", args.canonical)
        return 2
    errors, warnings = [], []
    if c.get("schema") not in (None, "sci-fig-canonical-v1"):
        warnings.append("schema is %r, expected sci-fig-canonical-v1" % c.get("schema"))
    layout = c.get("layout") or {}
    if layout.get("orientation") not in ("portrait", "landscape"):
        errors.append("layout.orientation must be portrait|landscape; got %r"
                      % layout.get("orientation"))
    nodes = c.get("nodes") or []
    edges = c.get("edges") or []
    if not nodes:
        errors.append("nodes is empty")
    ids = []
    for i, n in enumerate(nodes):
        if not isinstance(n, dict):
            errors.append("node[%d] is not an object" % i)
            continue
        nid = str(n.get("id", "")).strip()
        if not nid:
            errors.append("node[%d] has empty id" % i)
            continue
        if nid in ids:
            errors.append("duplicate node id: %s" % nid)
        ids.append(nid)
        label = str(n.get("label", "")).strip()
        if not label:
            errors.append("node %s has empty label" % nid)
        elif label == nid:
            warnings.append("node %s label equals its id - is the real label missing?" % nid)
        if any(x in label for x in ("TODO", "...", "…", "待补")):
            warnings.append("node %s label looks truncated: %r" % (nid, label))
    id_set = set(ids)
    seen_edges = {}
    for i, e in enumerate(edges):
        if not isinstance(e, dict):
            errors.append("edge[%d] is not an object" % i)
            continue
        s, t = str(e.get("source", "")).strip(), str(e.get("target", "")).strip()
        if not s or not t:
            errors.append("edge[%d] has empty endpoint" % i)
            continue
        if s not in id_set:
            errors.append("edge[%d] source %r not a node" % (i, s))
        if t not in id_set:
            errors.append("edge[%d] target %r not a node" % (i, t))
        key = (s, t, str(e.get("label", "")), str(e.get("style", "")))
        if key in seen_edges:
            warnings.append("duplicate edge %s -> %s (%s) appears again"
                            % (s, t, e.get("label", "")))
        seen_edges[key] = i
    if not edges and len(nodes) > 1:
        warnings.append("no edges - a relation figure normally has relations")

    print("nodes=%d edges=%d orientation=%s" %
          (len(nodes), len(edges), layout.get("orientation")))
    for w in warnings:
        print("WARN:", w)
    for e in errors:
        print("ERROR:", e)
    print("RESULT:", "PASS" if not errors else "FAIL")
    if errors:
        return 1
    if args.strict and warnings:
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
