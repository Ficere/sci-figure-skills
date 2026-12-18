#!/usr/bin/env python3
"""validate_canonical.py - gate the single source of truth before rendering.

Checks (all deterministic, no network):
  * schema: ids, kinds, styles, zones, layout, legend, data_encoding
  * referential integrity: edges point at real nodes, zones exist, encoding keys exist
  * provenance: every node/edge has a `source`; quotes are found in the cited lines
  * semantics: route edges must not run backwards unless marked feedback/control/dependency;
    every cycle must contain at least one feedback/control/inhibit edge
  * legend: used node kinds + edge kinds/styles are covered; no unused legend entries
  * numbers: values quoted in labels must also appear in the cited source
Exit 0 = PASS. Any ERROR blocks rendering; warnings are reported and kept in
<work>/validation_report.json.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

NODE_KINDS = {"device", "step", "stage", "material", "sample", "output", "decision",
              "module", "milestone", "entity", "other"}
EDGE_KINDS = {"flow", "signal", "control", "energy", "data", "feedback", "waste",
              "dependency", "inhibit", "other"}
EDGE_STYLES = {"arrow", "inhibit", "both", "dashed", "dotted", "none"}
ORIENT = {"landscape", "portrait"}
DIAGRAM_TYPES = {"apparatus", "route", "hybrid"}
DEFAULT_LEGEND = {
    "flow": "物料流", "signal": "信号", "control": "控制", "energy": "能量",
    "data": "数据", "feedback": "反馈/回流", "waste": "废料/排出",
    "dependency": "前后依赖", "inhibit": "抑制/阻断", "other": "其他",
    "device": "装置/部件", "step": "步骤", "stage": "阶段", "material": "物料/试剂",
    "sample": "样品", "output": "输出/产物", "decision": "判定", "module": "模块",
    "milestone": "里程碑", "entity": "实体",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--canonical", default="/app/work/canonical.json")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--strict-legend", action="store_true",
                    help="fail on unused legend entries (default: warning only)")
    ap.add_argument("--no-provenance", action="store_true",
                    help="draft mode: do not fail on missing sources")
    args = ap.parse_args()

    work = core.ensure_dir(args.work)
    canon = core.read_json(args.canonical, None)
    errors, warnings = [], []
    report = {"canonical": str(args.canonical), "errors": errors, "warnings": warnings}

    if not isinstance(canon, dict):
        errors.append("canonical.json missing or not a JSON object")
        core.write_json(work / "validation_report.json", report)
        print("RESULT: FAIL")
        for e in errors:
            print("ERROR:", e)
        return 1

    # ---------------------------------------------------------------- schema
    if not canon.get("case_id"):
        errors.append("case_id missing")
    if canon.get("diagram_type") not in DIAGRAM_TYPES:
        errors.append("diagram_type must be one of %s (got %r)"
                      % (sorted(DIAGRAM_TYPES), canon.get("diagram_type")))
    if not str(canon.get("title", "")).strip():
        warnings.append("title empty")
    layout = canon.get("layout") or {}
    if layout.get("orientation") not in ORIENT:
        errors.append("layout.orientation must be landscape|portrait (got %r)"
                      % layout.get("orientation"))
    nodes = canon.get("nodes")
    edges = canon.get("edges")
    if not isinstance(nodes, list) or not nodes:
        errors.append("nodes must be a non-empty list")
        nodes = []
    if not isinstance(edges, list):
        errors.append("edges must be a list")
        edges = []

    zones = canon.get("zones") or []
    zmap = {}
    for i, z in enumerate(zones):
        if not z.get("id"):
            errors.append("zone #%d has no id" % (i + 1))
            continue
        if z["id"] in zmap:
            errors.append("duplicate zone id %r" % z["id"])
        zmap[z["id"]] = z
        if "order" in z and not isinstance(z["order"], (int, float)):
            errors.append("zone %s order must be numeric" % z["id"])

    nmap = {}
    for i, n in enumerate(nodes):
        nid = n.get("id")
        if not nid:
            errors.append("node #%d has no id" % (i + 1))
            continue
        if nid in nmap:
            errors.append("duplicate node id %r" % nid)
        nmap[nid] = n
        if not str(n.get("label", "")).strip():
            errors.append("node %s has an empty label" % nid)
        kind = n.get("kind", "other")
        if kind not in NODE_KINDS:
            errors.append("node %s has unknown kind %r (allowed: %s)"
                          % (nid, kind, sorted(NODE_KINDS)))
        nz = n.get("zone")
        if nz and nz not in zmap:
            errors.append("node %s references unknown zone %r" % (nid, nz))
        if not args.no_provenance and not n.get("source"):
            errors.append("node %s has no source (file#Lx); record provenance or "
                          "'unspecified' + uncertainties" % nid)
        if n.get("shape") and n["shape"] not in ("box", "rounded", "oval", "pill",
                                                 "underline", "diamond"):
            errors.append("node %s has unknown shape %r" % (nid, n.get("shape")))
        if "value" in n and not isinstance(n["value"], (int, float)):
            errors.append("node %s value must be numeric" % nid)

    for i, e in enumerate(edges):
        eid = e.get("id") or ("e%d" % (i + 1))
        e.setdefault("id", eid)
        if not e.get("source") or not e.get("target"):
            errors.append("edge %s missing source/target" % eid)
            continue
        if e["source"] not in nmap:
            errors.append("edge %s source %r not a node" % (eid, e["source"]))
        if e["target"] not in nmap:
            errors.append("edge %s target %r not a node" % (eid, e["target"]))
        kind = e.get("kind", "flow")
        if kind not in EDGE_KINDS:
            errors.append("edge %s has unknown kind %r (allowed: %s)"
                          % (eid, kind, sorted(EDGE_KINDS)))
        style = e.get("style")
        if style and style not in EDGE_STYLES:
            errors.append("edge %s has unknown style %r (allowed: %s)"
                          % (eid, style, sorted(EDGE_STYLES)))
        if e["source"] == e["target"] and kind not in ("feedback", "control", "inhibit"):
            warnings.append("edge %s is a self-loop but kind=%s (expected feedback)" % (eid, kind))
        if not args.no_provenance and not (e.get("source_ref") or e.get("source")):
            errors.append("edge %s has no source_ref (file#Lx)" % eid)

    # ------------------------------------------------------------ provenance
    cache = {}
    checked, missing_quotes, unresolvable = 0, [], []
    all_items = [("node", n, n.get("source"), n.get("evidence")) for n in nodes] + \
                [("edge", e, e.get("source_ref") or e.get("source"), e.get("evidence"))
                 for e in edges]
    for tag, item, ref, quote in all_items:
        if not ref:
            continue
        name, a, b = core.parse_source_ref(ref)
        if str(ref).strip().lower() in ("unspecified", "not_specified", "missing", "n/a"):
            unresolvable.append("%s %s: source marked %s" % (tag, item.get("id"), ref))
            continue
        text, a, b, path = core.load_cited_text(args.input, ref, cache)
        if path is None:
            unresolvable.append("%s %s: cannot resolve %r" % (tag, item.get("id"), ref))
            continue
        if quote:
            checked += 1
            if not core.quote_found(quote, text):
                missing_quotes.append({"item": "%s %s" % (tag, item.get("id")),
                                       "ref": ref, "quote": str(quote)[:120]})
    for u in unresolvable:
        if args.no_provenance:
            warnings.append(u)
        else:
            errors.append("provenance unresolved: " + u)
    for m in missing_quotes:
        errors.append("quote not found at cited source: %(item)s @ %(ref)s :: %(quote)s" % m)
    report["citations"] = {"checked": checked, "missing": missing_quotes,
                           "unresolved": unresolvable}

    # --------------------------------------------------------------- legend
    legend = canon.get("legend")
    if not isinstance(legend, list) or not legend:
        errors.append("legend must be a non-empty list (edge/node/encoding entries)")
        legend = []
    used_edges = {(e.get("kind", "flow"), e.get("style") or "") for e in edges}
    used_nodes = {n.get("kind", "other") for n in nodes}
    legend_keys = set()
    for i, item in enumerate(legend):
        key = item.get("key")
        if not key:
            errors.append("legend item #%d has no key" % (i + 1))
            continue
        if key in legend_keys:
            errors.append("duplicate legend key %r" % key)
        legend_keys.add(key)
        if not item.get("label"):
            errors.append("legend item %r has no label" % key)
    for kind, style in sorted(used_edges):
        style_key = "style:" + style if style else ""
        covered = (kind in legend_keys or style in legend_keys or (kind + ":" + style) in legend_keys)
        if not covered:
            if kind in DEFAULT_LEGEND:
                warnings.append("edge kind %r/%r auto-filled in legend from defaults"
                                % (kind, style))
            else:
                errors.append("legend does not cover edge kind %r" % kind)
    for kind in sorted(used_nodes):
        if kind not in legend_keys:
            if kind in DEFAULT_LEGEND:
                warnings.append("node kind %r auto-filled in legend from defaults" % kind)
            else:
                errors.append("legend does not cover node kind %r" % kind)
    if args.strict_legend:
        for key in legend_keys:
            if key.startswith("style:") or key.startswith("encoding"):
                continue
            if key not in used_nodes and key not in {k for k, _ in used_edges} \
                    and key not in {s for _, s in used_edges if s}:
                errors.append("legend entry %r is not used by any node/edge" % key)
    else:
        for key in legend_keys:
            if key.startswith("style:") or key.startswith("encoding"):
                continue
            if key not in used_nodes and key not in {k for k, _ in used_edges} \
                    and key not in {s for _, s in used_edges if s}:
                warnings.append("legend entry %r not used by any node/edge" % key)

    # -------------------------------------------------------- data encoding
    enc = canon.get("data_encoding") or []
    if not isinstance(enc, list):
        errors.append("data_encoding must be a list")
        enc = []
    for i, item in enumerate(enc):
        ch = item.get("channel")
        if ch not in ("node_size", "edge_width", "node_color", "edge_color"):
            errors.append("data_encoding #%d has unknown channel %r" % (i + 1, ch))
            continue
        mapping = item.get("mapping")
        if isinstance(mapping, dict):
            mapping = [{"key": k, "value": v} for k, v in mapping.items()]
        if not isinstance(mapping, list) or not mapping:
            errors.append("data_encoding %r mapping must be a non-empty list/dict" % ch)
            continue
        for m in mapping:
            key = m.get("key") or m.get("id")
            if ch.startswith("node"):
                if key not in nmap:
                    errors.append("data_encoding %r references unknown node %r" % (ch, key))
            else:
                if key not in {e.get("id") for e in edges}:
                    errors.append("data_encoding %r references unknown edge %r" % (ch, key))
            if not isinstance(m.get("value"), (int, float)):
                errors.append("data_encoding %r value for %r must be numeric" % (ch, key))

    # -------------------------------------------------------------- semantics
    order = {}
    for i, z in enumerate(sorted(zones, key=lambda z: z.get("order", 0))):
        order[z.get("id")] = i
    if len(order) and canon.get("diagram_type") in ("route", "hybrid"):
        for e in edges:
            s, t = nmap.get(e.get("source")), nmap.get(e.get("target"))
            if not s or not t:
                continue
            zs, zt = s.get("zone"), t.get("zone")
            if zs in order and zt in order and order[zs] > order[zt] \
                    and e.get("kind") not in ("feedback", "control", "dependency", "inhibit"):
                errors.append("edge %s runs backwards across stages (%s -> %s) but kind=%r; "
                              "mark it feedback/control/dependency or fix direction"
                              % (e["id"], zs, zt, e.get("kind")))
    # cycle detection: every cycle needs a feedback/control/inhibit edge
    adj = {}
    for e in edges:
        adj.setdefault(e.get("source"), []).append(e)
    state, stack = {}, []

    def dfs(u):
        state[u] = 1
        for e in adj.get(u, []):
            v = e.get("target")
            if state.get(v, 0) == 1:
                cyc = [x["id"] for x in stack] + [e["id"]]
                kinds = [x.get("kind") for x in stack] + [e.get("kind")]
                if not any(k in ("feedback", "control", "inhibit") for k in kinds):
                    errors.append("cycle %s has no feedback/control/inhibit edge; mark the "
                                  "return path explicitly" % " -> ".join(str(c) for c in cyc))
            elif state.get(v, 0) == 0:
                stack.append(e)
                dfs(v)
                stack.pop()
        state[u] = 2

    for nid in nmap:
        if state.get(nid, 0) == 0:
            dfs(nid)

    # numbers in labels should exist in cited source
    num_re = re.compile(r"\d+(?:\.\d+)?")
    for n in nodes:
        ref, ev = n.get("source"), n.get("evidence")
        if not ref or not ev:
            continue
        text, _, _, _ = core.load_cited_text(args.input, ref, cache)
        if not text:
            continue
        for num in num_re.findall(n.get("label", "")):
            if num not in text:
                warnings.append("node %s label number %s not found in %s"
                                % (n.get("id"), num, ref))

    # --------------------------------------------------------------- summary
    report.update({
        "node_count": len(nodes), "edge_count": len(edges), "zone_count": len(zones),
        "legend_count": len(legend), "encoding_count": len(enc),
        "node_kinds": sorted(used_nodes),
        "edge_kinds": sorted({k for k, _ in used_edges}),
        "diagram_type": canon.get("diagram_type"),
        "orientation": layout.get("orientation"),
        "ok": not errors,
    })
    core.write_json(work / "validation_report.json", report)

    print("== validate canonical ==")
    print("nodes=%d edges=%d zones=%d legend=%d encoding=%d"
          % (len(nodes), len(edges), len(zones), len(legend), len(enc)))
    print("citations checked=%d missing=%d unresolved=%d"
          % (checked, len(missing_quotes), len(unresolvable)))
    for w in warnings:
        print("WARN:", w)
    for e in errors:
        print("ERROR:", e)
    print("RESULT:", "PASS" if not errors else "FAIL")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
