#!/usr/bin/env python3
"""validate_mechanism.py - gate the mechanism/pathway canonical model.

Usage:
  python3 scripts/validate_mechanism.py --canonical /app/work/canonical.json \
      --input /input --work /app/work [--strict-legend] [--no-provenance]

Checks:
  * schema: compartments / entities / interactions / legend / data_encoding
  * referential integrity: interaction endpoints, compartments, encoding keys
  * provenance: every entity/interaction has a source; the quoted `evidence`
    is found in the cited lines (never accept a paraphrase)
  * biology sanity: gene vs protein labels must not collide (entity labels are
    unique, case-insensitive), a `membrane_spanning` entity must sit in a
    `membrane` compartment, evidence_level/confidence must be valid, transport
    edges should cross compartments, a gene should not be labelled "* protein"
  * legend: covers every entity_type / interaction kind in use; unused entries warn
Exit 0 = PASS.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

ENTITY_TYPES = {"ligand", "receptor", "protein", "gene", "complex", "family",
                "metabolite", "cell_type", "organelle", "other"}
INTERACTION_KINDS = {"activation", "inhibition", "phosphorylation", "ubiquitination",
                     "binding", "recruitment", "transport", "expression", "degradation",
                     "feedback", "other"}
STYLES = {"arrow", "inhibit", "both", "dashed", "dotted", "none"}
EVIDENCE_LEVELS = {"strong", "moderate", "weak", "inferred", "reported"}
COMPARTMENT_KINDS = {"extracellular", "extracellular_matrix", "membrane", "cytoplasm",
                     "nucleus", "organelle", "other"}
DEFAULT_LEGEND = {
    "ligand": "配体", "receptor": "受体", "protein": "蛋白", "gene": "基因",
    "complex": "复合物", "family": "家族", "metabolite": "代谢物", "cell_type": "细胞类型",
    "organelle": "细胞器", "other": "其他实体",
    "activation": "激活", "inhibition": "抑制", "phosphorylation": "磷酸化",
    "ubiquitination": "泛素化", "binding": "结合", "recruitment": "募集",
    "transport": "转运", "expression": "表达", "degradation": "降解",
    "feedback": "反馈",
    "extracellular": "胞外空间", "extracellular_matrix": "细胞外基质",
    "membrane": "细胞膜", "cytoplasm": "细胞质", "nucleus": "细胞核",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--canonical", default="/app/work/canonical.json")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--strict-legend", action="store_true")
    ap.add_argument("--no-provenance", action="store_true")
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
    if not str(canon.get("title", "")).strip():
        warnings.append("title empty")
    layout = canon.get("layout") or {}
    if layout.get("orientation") not in (None, "portrait", "landscape"):
        errors.append("layout.orientation must be portrait|landscape (got %r)"
                      % layout.get("orientation"))

    comps = canon.get("compartments") or []
    if not isinstance(comps, list):
        errors.append("compartments must be a list")
        comps = []
    cmap, order = {}, {}
    for i, c in enumerate(comps):
        cid = c.get("id")
        if not cid:
            errors.append("compartment #%d has no id" % (i + 1))
            continue
        if cid in cmap:
            errors.append("duplicate compartment id %r" % cid)
        cmap[cid] = c
        if c.get("kind") and c["kind"] not in COMPARTMENT_KINDS:
            errors.append("compartment %s has unknown kind %r (allowed: %s)"
                          % (cid, c["kind"], sorted(COMPARTMENT_KINDS)))
        if "order" in c and not isinstance(c["order"], (int, float)):
            errors.append("compartment %s order must be numeric" % cid)
    for i, c in enumerate(sorted(comps, key=lambda c: c.get("order", 10 ** 6))):
        order[c.get("id")] = i

    ents = canon.get("entities")
    ints = canon.get("interactions")
    if not isinstance(ents, list) or not ents:
        errors.append("entities must be a non-empty list")
        ents = []
    if not isinstance(ints, list):
        errors.append("interactions must be a list")
        ints = []

    emap, label_seen = {}, {}
    for i, e in enumerate(ents):
        eid = e.get("id")
        if not eid:
            errors.append("entity #%d has no id" % (i + 1))
            continue
        if eid in emap:
            errors.append("duplicate entity id %r" % eid)
        emap[eid] = e
        name = str(e.get("label") or e.get("name") or "").strip()
        if not name:
            errors.append("entity %s has an empty label" % eid)
        key = core.normalize_ws(name)
        if key:
            if key in label_seen:
                errors.append("entity label %r collides with %r (gene and protein or two "
                              "species must be disambiguated, e.g. 'human TP53' vs "
                              "'p53 protein')" % (name, label_seen[key]))
            label_seen[key] = eid
        et = e.get("entity_type", "other")
        if et not in ENTITY_TYPES:
            errors.append("entity %s has unknown entity_type %r (allowed: %s)"
                          % (eid, et, sorted(ENTITY_TYPES)))
        cid = e.get("compartment")
        if cid and cid not in cmap:
            errors.append("entity %s references unknown compartment %r" % (eid, cid))
        if e.get("membrane_spanning") and cid in cmap and cmap[cid].get("kind") != "membrane":
            errors.append("entity %s is membrane_spanning but sits in compartment %r "
                          "(kind=%r); place it in a compartment of kind 'membrane'"
                          % (eid, cid, cmap[cid].get("kind")))
        if et == "gene" and re.search(r"(protein|蛋白)$", name, re.I):
            warnings.append("gene %s label ends with 'protein'; genes are italic symbols "
                            "(e.g. 'TP53'), proteins are the product (e.g. 'p53 protein')" % eid)
        if et == "protein" and re.search(r"(gene|基因)$", name, re.I):
            warnings.append("protein %s label ends with 'gene'; check gene vs protein naming" % eid)
        if e.get("species") and not str(e.get("label") or "").lower().startswith(
                str(e.get("species")).lower()):
            warnings.append("entity %s species=%r is not shown in the label; include the "
                            "species prefix or note it in the legend" % (eid, e.get("species")))
        if "confidence" in e and not (isinstance(e["confidence"], (int, float))
                                      and 0 <= e["confidence"] <= 1):
            errors.append("entity %s confidence must be in [0,1]" % eid)
        if not args.no_provenance and not e.get("source"):
            errors.append("entity %s has no source (file#Lx)" % eid)

    for i, it in enumerate(ints):
        iid = it.get("id") or ("i%d" % (i + 1))
        it.setdefault("id", iid)
        if not it.get("source") or not it.get("target"):
            errors.append("interaction %s missing source/target" % iid)
            continue
        if it["source"] not in emap:
            errors.append("interaction %s source %r not an entity" % (iid, it["source"]))
        if it["target"] not in emap:
            errors.append("interaction %s target %r not an entity" % (iid, it["target"]))
        kind = it.get("kind", "other")
        if kind not in INTERACTION_KINDS:
            errors.append("interaction %s has unknown kind %r (allowed: %s)"
                          % (iid, kind, sorted(INTERACTION_KINDS)))
        st = it.get("style")
        if st and st not in STYLES:
            errors.append("interaction %s has unknown style %r (allowed: %s)"
                          % (iid, st, sorted(STYLES)))
        lvl = it.get("evidence_level")
        if lvl is not None and lvl not in EVIDENCE_LEVELS:
            errors.append("interaction %s has unknown evidence_level %r (allowed: %s)"
                          % (iid, lvl, sorted(EVIDENCE_LEVELS)))
        if "confidence" in it and not (isinstance(it["confidence"], (int, float))
                                       and 0 <= it["confidence"] <= 1):
            errors.append("interaction %s confidence must be in [0,1]" % iid)
        if not args.no_provenance and not (it.get("source_ref") or it.get("source")):
            errors.append("interaction %s has no source_ref (file#Lx)" % iid)
        s, t = emap.get(it["source"]), emap.get(it["target"])
        if kind == "transport" and s and t and s.get("compartment") == t.get("compartment") \
                and s.get("compartment"):
            warnings.append("transport interaction %s stays in one compartment (%s); verify "
                            "the translocation direction" % (iid, s.get("compartment")))
        if it["source"] == it["target"] and kind not in ("feedback", "activation", "inhibition"):
            warnings.append("self interaction %s kind=%s; expected feedback/activation" % (iid, kind))

    # ------------------------------------------------------------ provenance
    cache = {}
    checked, missing_quotes, unresolvable = 0, [], []
    items = [("entity", e, e.get("source"), e.get("evidence")) for e in ents] + \
            [("interaction", it, it.get("source_ref") or it.get("source"), it.get("evidence"))
             for it in ints]
    for tag, item, ref, quote in items:
        if not ref:
            continue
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
        errors.append("legend must be a non-empty list")
        legend = []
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
    used_types = {e.get("entity_type", "other") for e in ents}
    used_kinds = {it.get("kind", "other") for it in ints}
    for t in sorted(used_types):
        if t not in legend_keys:
            if t in DEFAULT_LEGEND:
                warnings.append("entity_type %r auto-filled in legend from defaults" % t)
            else:
                errors.append("legend does not cover entity_type %r" % t)
    for k in sorted(used_kinds):
        if k not in legend_keys and ("kind:" + k) not in legend_keys:
            if k in DEFAULT_LEGEND:
                warnings.append("interaction kind %r auto-filled in legend from defaults" % k)
            else:
                errors.append("legend does not cover interaction kind %r" % k)
    for key in legend_keys:
        if key.startswith("style:") or key.startswith("evidence:") or key.startswith("encoding"):
            continue
        if key in used_types or key in used_kinds:
            continue
        if args.strict_legend:
            errors.append("legend entry %r is not used by any entity/interaction" % key)
        else:
            warnings.append("legend entry %r not used by any entity/interaction" % key)

    # -------------------------------------------------------- data encoding
    enc = canon.get("data_encoding") or []
    if not isinstance(enc, list):
        errors.append("data_encoding must be a list")
        enc = []
    for i, item in enumerate(enc):
        ch = item.get("channel")
        if ch not in ("node_size", "node_color", "edge_width", "edge_color"):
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
                if key not in emap:
                    errors.append("data_encoding %r references unknown entity %r" % (ch, key))
            else:
                if key not in {it.get("id") for it in ints}:
                    errors.append("data_encoding %r references unknown interaction %r"
                                  % (ch, key))
            if not isinstance(m.get("value"), (int, float)):
                errors.append("data_encoding %r value for %r must be numeric" % (ch, key))

    # ------------------------------------------------------ number cross-check
    num_re = re.compile(r"\d+(?:\.\d+)?")
    for e in ents:
        ref, ev = e.get("source"), e.get("evidence")
        if not ref or not ev:
            continue
        text, _, _, _ = core.load_cited_text(args.input, ref, cache)
        if not text:
            continue
        for num in num_re.findall(str(e.get("label", ""))):
            if num not in text:
                warnings.append("entity %s label number %s not found in %s"
                                % (e.get("id"), num, ref))

    # --------------------------------------------------------------- summary
    comp_kinds = {c.get("kind") for c in comps if c.get("kind")}
    report.update({
        "entity_count": len(ents), "interaction_count": len(ints),
        "compartment_count": len(comps), "legend_count": len(legend),
        "encoding_count": len(enc),
        "entity_types": sorted(used_types), "interaction_kinds": sorted(used_kinds),
        "compartment_kinds": sorted(k for k in comp_kinds if k),
        "evidence_levels": sorted({it.get("evidence_level") for it in ints
                                   if it.get("evidence_level")}),
        "orientation": layout.get("orientation") or "portrait",
        "ok": not errors,
    })
    core.write_json(work / "validation_report.json", report)

    print("== validate mechanism ==")
    print("entities=%d interactions=%d compartments=%d legend=%d encoding=%d"
          % (len(ents), len(ints), len(comps), len(legend), len(enc)))
    print("compartment kinds:", sorted(k for k in comp_kinds if k),
          "| evidence levels:", report["evidence_levels"])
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
