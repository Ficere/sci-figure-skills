#!/usr/bin/env python3
"""extract_mechanism.py - proposal of a traceable mechanism model from source text.

Usage:
  python3 scripts/extract_mechanism.py --input /input --work /app/work [--write-skeleton]

Never invents biology: it proposes entity/compartment/interaction candidates
from sentences, every candidate carries `source` (file#Lx) and `evidence`
(the quoted sentence).  The agent must confirm labels (gene vs protein, species
prefix, complexes/families) and directions before writing canonical.json.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

COMPARTMENT_WORDS = [
    ("extracellular", "胞外", "extracellular", "extracellular space", "secreted", "ligand"),
    ("extracellular_matrix", "细胞外基质", "extracellular matrix", "ECM"),
    ("membrane", "细胞膜", "质膜", "膜上", "plasma membrane", "membrane", "transmembrane"),
    ("cytoplasm", "细胞质", "胞浆", "胞质", "cytoplasm", "cytosol", "cytosolic"),
    ("nucleus", "细胞核", "核内", "核中", "nucleus", "nuclear"),
    ("organelle", "线粒体", "内质网", "高尔基", "溶酶体", "mitochond", "endoplasmic",
     "Golgi", "lysosom"),
]
ENTITY_WORDS = [
    ("gene", "基因", "gene", "mRNA", "transcript"),
    ("receptor", "受体", "receptor", "RTK", "GPCR", "channel"),
    ("protein", "蛋白", "protein", "kinase", "phosphatase", "enzyme", "factor"),
    ("complex", "复合物", "complex"),
    ("family", "家族", "family"),
    ("ligand", "配体", "ligand", "cytokine", "hormone", "growth factor", "GF"),
    ("metabolite", "代谢物", "metabolite", "second messenger", "cAMP", "Ca2+"),
    ("cell_type", "细胞", "cell type", "T cell", "macrophage", "neuron"),
    ("organelle", "细胞器", "organelle", "mitochondri", "ribosome"),
]
VERBS = [
    ("inhibition", r"抑制|阻断|阻止|下调|inhibit\w*|suppress\w*|block\w*|repress\w*"),
    ("activation", r"激活|促进|诱导|上调|activate\w*|promot\w*|induc\w*|stimulat\w*"),
    ("phosphorylation", r"磷酸化|phosphorylat\w*"),
    ("ubiquitination", r"泛素化|ubiquitinat\w*"),
    ("binding", r"结合|bind\w*|binding|associat\w*|interact\w*"),
    ("recruitment", r"募集|招募|recruit\w*"),
    ("transport", r"转运|易位|入核|出核|转位|translocat\w*|transport\w*|import\w*|export\w*"),
    ("expression", r"表达|转录|express\w*|transcri\w*"),
    ("degradation", r"降解|degrad\w*"),
    ("feedback", r"反馈|feedback"),
]
NAME_RE = re.compile(r"(?<![A-Za-z0-9])([A-Z][A-Za-z0-9\-/]{1,9}(?:-[A-Za-z0-9]+)?)(?![A-Za-z0-9])")
CN_NAME_RE = re.compile(r"([\u4e00-\u9fffA-Za-z0-9\-]{2,12})(?:蛋白|受体|激酶|基因|复合物|配体|因子|磷酸酶|转录因子)")


def slug(text, prefix, taken):
    base = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "-", str(text)).strip("-")[:24].lower()
    base = base or "item"
    cand = "%s-%s" % (prefix, base)
    i = 2
    while cand in taken:
        cand = "%s-%s-%d" % (prefix, base, i)
        i += 1
    taken.add(cand)
    return cand


def build_index(input_dir):
    idx = []
    for row in core.material_files(input_dir):
        if row["kind"] not in ("text", "pdf", "office", "svg"):
            continue
        text, how = core.load_text(Path(input_dir) / row["path"])
        if not text:
            continue
        idx.append({"path": row["path"], "text": text, "extractor": how,
                    "lines": text.splitlines(), "sha256": row["sha256"]})
    return idx


def detect_compartments(idx):
    found = []
    for doc in idx:
        for ln_no, raw in enumerate(doc["lines"], 1):
            low = raw.lower()
            for kind, *words in COMPARTMENT_WORDS:
                if any(w.lower() in low for w in words):
                    if kind not in [c["kind"] for c in found]:
                        found.append({"id": kind, "label": None, "kind": kind,
                                      "order": len(found) + 1,
                                      "source": "%s#L%d" % (doc["path"], ln_no),
                                      "evidence": raw.strip()[:200]})
    return found


def detect_entities(idx):
    cands, taken = [], set()
    for doc in idx:
        for ln_no, raw in enumerate(doc["lines"], 1):
            line = raw.strip()
            if not line:
                continue
            ref = "%s#L%d" % (doc["path"], ln_no)
            names = set()
            for m in NAME_RE.finditer(line):
                n = m.group(1)
                if n.lower() in ("and", "the", "with", "from", "this", "that", "figure",
                                 "table", "fig", "supplementary", "gfp", "dna", "rna",
                                 "mrna", "uv", "pbs", "dmso"):
                    continue
                if len(n) < 2:
                    continue
                names.add(n)
            for m in CN_NAME_RE.finditer(line):
                names.add(m.group(1))
            for n in sorted(names, key=lambda x: line.find(x)):
                etype = "other"
                for kind, *words in ENTITY_WORDS:
                    if any(w in line for w in words):
                        etype = kind
                        break
                # refine: all-caps short symbols with receptor/kinase context
                if re.search(r"(%s).{0,14}(受体|receptor)" % re.escape(n), line, re.I):
                    etype = "receptor"
                elif re.search(r"(%s).{0,14}(基因|gene)" % re.escape(n), line, re.I):
                    etype = "gene"
                elif re.search(r"(%s).{0,14}(蛋白|protein|kinase|磷酸酶|enzyme)" %
                               re.escape(n), line, re.I):
                    etype = "protein"
                key = core.normalize_ws(n)
                if key in taken:
                    continue
                taken.add(key)
                nid = slug(n, "ent", set())
                cands.append({"id": nid, "label": n, "name": n, "entity_type": etype,
                              "compartment": None, "source": ref,
                              "evidence": line[:240]})
    return cands[:120]


def detect_interactions(idx, ents):
    names = [e["label"] for e in ents]
    by_name = {e["label"]: e for e in ents}
    ints, taken = [], set()
    for doc in idx:
        for ln_no, raw in enumerate(doc["lines"], 1):
            line = raw.strip()
            if not line or len(line) < 8:
                continue
            kinds = [k for k, pat in VERBS if re.search(pat, line, re.I)]
            if not kinds:
                continue
            present = [n for n in sorted(names, key=lambda x: line.find(x))
                       if n and n in line]
            if len(present) < 2:
                continue
            kind = kinds[0]
            src, tgt = by_name[present[0]], by_name[present[1]]
            lvl = "reported"
            if re.search(r"推断|可能|推测|假设|proposed|putative|likely|inferred|suggest", line, re.I):
                lvl = "inferred"
            elif re.search(r"弱|部分|weak|partial|modest", line, re.I):
                lvl = "weak"
            key = (src["id"], tgt["id"], kind)
            if key in taken:
                continue
            taken.add(key)
            ints.append({"id": slug("%s-%s-%s" % (src["id"], tgt["id"], kind), "int", set()),
                         "source": src["id"], "target": tgt["id"], "kind": kind,
                         "label": "", "evidence_level": lvl,
                         "source_ref": "%s#L%d" % (doc["path"], ln_no),
                         "evidence": line[:240], "inferred_from": "sentence verb"})
    return ints[:160]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--write-skeleton", action="store_true")
    args = ap.parse_args()
    work = core.ensure_dir(args.work)
    idx = build_index(args.input)
    comps = detect_compartments(idx)
    ents = detect_entities(idx)
    ints = detect_interactions(idx, ents)
    unresolved = []
    if not ents:
        unresolved.append({"what": "no entity candidates extracted",
                           "hint": "read materials manually and add entities with sources"})
    if not ints:
        unresolved.append({"what": "no interaction candidates extracted",
                           "hint": "map verbs manually; never invent interactions"})
    by_id = {e["id"]: e for e in ents}
    for it in ints:
        s = by_id.get(it["source"])
        if s and s.get("compartment") is None:
            # hint from the cited sentence if a compartment word appears there
            for kind, *words in COMPARTMENT_WORDS:
                if any(w.lower() in it.get("evidence", "").lower() for w in words):
                    s["compartment"] = kind
                    break
    extracted = {
        "input_files": [{"path": d["path"], "sha256": d["sha256"],
                         "extractor": d["extractor"], "lines": len(d["lines"])}
                        for d in idx],
        "candidates": {"compartments": comps, "entities": ents,
                       "interactions": ints},
        "unresolved": unresolved,
        "note": "Candidates are hints. Confirm gene vs protein naming, species prefix, "
                "compartment assignment and interaction direction against source lines.",
    }
    core.write_json(work / "extracted.json", extracted)
    if args.write_skeleton:
        title = "Untitled mechanism"
        for d in idx:
            for ln in d["lines"][:10]:
                if ln.strip().startswith("#"):
                    title = ln.strip().lstrip("#").strip()
                    break
            if title != "Untitled mechanism":
                break
        skel = {
            "case_id": "REPLACE-copy from case_digest.json",
            "diagram_type": "mechanism", "title": title, "subtitle": "",
            "layout": {"orientation": "portrait"},
            "compartments": comps or [{"id": "cytoplasm", "label": "细胞质",
                                       "kind": "cytoplasm", "order": 1}],
            "entities": ents, "interactions": ints,
            "legend": [], "data_encoding": [], "annotations": [],
            "uncertainties": ["draft extracted automatically; verify every entity, "
                              "compartment and interaction"],
            "provenance": [{"what": "draft", "how": "extract_mechanism.py"}],
        }
        core.write_json(work / "canonical.draft.json", skel)
        print("wrote", work / "canonical.draft.json")
    print("== extracted mechanism candidates ==")
    print("files=%d compartments=%d entities=%d interactions=%d"
          % (len(idx), len(comps), len(ents), len(ints)))
    for e in ents[:10]:
        print("  [%s] %-12s %-28s @ %s" % (e["id"][:12], e["entity_type"],
                                           e["label"][:28], e["source"]))
    for it in ints[:10]:
        print("  %s -%s-> %s (%s)" % (it["source"], it["kind"], it["target"],
                                      it["source_ref"]))
    if unresolved:
        print("unresolved:", json.dumps(unresolved, ensure_ascii=False))
    print("wrote", work / "extracted.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
