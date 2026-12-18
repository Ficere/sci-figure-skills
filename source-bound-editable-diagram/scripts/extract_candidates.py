#!/usr/bin/env python3
"""extract_candidates.py — draft entity / relation / data-table candidates
from the input materials, each with an exact quote + file + line.

This is a *drafting aid*, not an oracle: the agent must verify every candidate
against the quoted line and drop anything the source does not support.  The
draft's purpose is to anchor the canonical model's `source` objects in real
quotes so `validate_canonical.py` can machine-verify provenance.

Usage:
  python3 extract_candidates.py --input /input --work /app/work
  -> <work>/extracted_candidates.json
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import diagramlib as dl  # noqa: E402

SKIP_NAMES = {"case.json", "task.md", "TASK.md", "SKILL.md", "SUBMISSION.md", "example-input.json"}
SKIP_PART = ("output-contract", "output_contract")
TEXT_EXT = {".md", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml", ".rst", ".tex", ".bib"}

EN_CUES = [
    (r"activates?|stimulates?|promotes?|induces?|up-?regulates?|enhances?", "activates"),
    (r"inhibits?|suppresses?|represses?|blocks?|down-?regulates?|attenuates?", "inhibits"),
    (r"binds?(?:\s+to)?|interacts?\s+with|complexes?\s+with", "binds"),
    (r"phosphorylates?", "phosphorylates"),
    (r"transports?|translocates?|imports?|exports?|secretes?", "transports"),
    (r"leads?\s+to|causes?|drives?|results?\s+in|triggers?", "leads_to"),
    (r"express(?:es|ed)?|encodes?", "expresses"),
    (r"contains?|comprises?|includes?", "contains"),
]
CN_CUES = [
    ("抑制|阻断|下调|削弱", "inhibits"),
    ("激活|促进|诱导|上调|增强", "activates"),
    ("结合|互作|相互作用", "binds"),
    ("磷酸化", "phosphorylates"),
    ("转运|转位|分泌|输入|输出", "transports"),
    ("导致|引起|驱动|触发", "leads_to"),
    ("表达|编码", "expresses"),
    ("包含|包括", "contains"),
]

ENT_PATTERNS = [
    ("gene_like", re.compile(r"\b(?:[A-Z][A-Z0-9]{1,7}|[A-Z][a-z]{1,3}[0-9]{1,3}[A-Za-z0-9/\-]*)\b")),
    ("styled", re.compile(r"\*\*([^*]{2,48})\*\*|`([^`]{2,48})`")),
    ("cn_term", re.compile(r"[\u4e00-\u9fff]{1,8}(?:细胞|蛋白|基因|通路|因子|受体|酶|组织|器官|分子|复合物|颗粒|抗体)")),
    ("cap_phrase", re.compile(r"\b(?:[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,}){0,3})\b")),
]


def find_tables(inp: Path, files):
    tables = []
    for f in files:
        p = inp / f["path"]
        ext = p.suffix.lower()
        if ext in (".csv", ".tsv"):
            try:
                txt = (dl.read_text(p) or "").lstrip("\ufeff")
                delim = "\t" if ext == ".tsv" else ","
                rows = list(csv.reader(txt.splitlines(), delimiter=delim))
                if rows:
                    tables.append({"file": f["path"], "kind": "csv", "columns": [c.strip() for c in rows[0]],
                                   "rows": max(0, len(rows) - 1), "head": rows[1:4], "sha256": f["sha256"]})
            except Exception as exc:
                tables.append({"file": f["path"], "kind": "csv", "error": str(exc)})
        elif ext == ".json":
            try:
                obj = json.loads(dl.read_text(p) or "")
            except Exception:
                continue
            if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                tables.append({"file": f["path"], "kind": "json-array",
                               "columns": list(obj[0].keys()), "rows": len(obj), "head": obj[:2],
                               "sha256": f["sha256"]})
            elif isinstance(obj, dict):
                for k, v in obj.items():
                    if isinstance(v, list) and v and isinstance(v[0], dict):
                        tables.append({"file": f["path"], "kind": f"json-array:{k}",
                                       "columns": list(v[0].keys()), "rows": len(v), "head": v[:2],
                                       "sha256": f["sha256"]})
    return tables


def scan_text(rel, text, ent_counter, ent_examples, rel_candidates):
    lines = text.splitlines()
    for ln, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or len(line) > 1200:
            continue
        quote = line[:300]
        # --- English relation cues ---
        for pat, rtype in EN_CUES:
            rx = re.compile(
                r"([A-Za-z0-9][A-Za-z0-9\u03b1-\u03c9\u0391-\u03a9\-_/+.]*(?:\s+[A-Za-z0-9\-/+]+){0,3})\s+"
                r"(?:directly\s+|strongly\s+|partially\s+|also\s+|then\s+)?(?:" + pat + r")\s+"
                r"([A-Za-z0-9][A-Za-z0-9\u03b1-\u03c9\u0391-\u03a9\-_/+.]*(?:\s+[A-Za-z0-9\-/+]+){0,3})",
                re.IGNORECASE)
            for m in rx.finditer(line):
                head = m.group(1).strip()
                tail = m.group(2).strip()
                if len(head) < 2 or len(tail) < 2:
                    continue
                if head.lower() in {"it", "this", "that", "these", "the", "we", "they"}:
                    continue
                rel_candidates.append({"head": head, "tail": tail, "type": rtype,
                                       "cue": m.group(0)[:140], "quote": quote,
                                       "file": rel, "line": ln})
        # --- arrow notation ---
        for m in re.finditer(r"([A-Za-z0-9\u4e00-\u9fff\-_/+]{2,30})\s*(→|->|=>|-->>)\s*([A-Za-z0-9\u4e00-\u9fff\-_/+]{2,30})", line):
            rel_candidates.append({"head": m.group(1), "tail": m.group(3), "type": "leads_to",
                                   "cue": m.group(0)[:140], "quote": quote, "file": rel, "line": ln})
        for m in re.finditer(r"([A-Za-z0-9\u4e00-\u9fff\-_/+]{2,30})\s*(⊣|\|—|-\\|-\[|\|)\s*([A-Za-z0-9\u4e00-\u9fff\-_/+]{2,30})", line):
            rel_candidates.append({"head": m.group(1), "tail": m.group(3), "type": "inhibits",
                                   "cue": m.group(0)[:140], "quote": quote, "file": rel, "line": ln})
        # --- Chinese relation cues (no spaces) ---
        for pat, rtype in CN_CUES:
            rx = re.compile(r"([\u4e00-\u9fffA-Za-z0-9\-]{2,14})\s*(?:" + pat + r")\s*(?:了|的)?\s*([\u4e00-\u9fffA-Za-z0-9\-]{2,14})")
            for m in rx.finditer(line):
                rel_candidates.append({"head": m.group(1), "tail": m.group(2), "type": rtype,
                                       "cue": m.group(0)[:140], "quote": quote, "file": rel, "line": ln})
        # --- entity candidates ---
        for kind, rx in ENT_PATTERNS:
            for m in rx.finditer(line):
                if kind == "styled":
                    tok = (m.group(1) or m.group(2) or "").strip()
                else:
                    tok = m.group(0).strip()
                if not tok or len(tok) < 2:
                    continue
                if kind == "gene_like" and tok.upper() in {"DNA", "RNA", "PCR", "ATP", "GTP", "PBS", "SD", "SEM",
                                                            "CSV", "JSON", "SVG", "PDF", "PNG", "FIGURE", "TABLE",
                                                            "AND", "THE", "FOR", "WITH", "FROM", "NOT", "ALL",
                                                            "A", "I", "ID", "SD", "SE", "CI", "OR", "HR", "WT", "KO"}:
                    continue
                if kind == "cap_phrase" and tok.lower() in {"the", "this", "figure", "table", "data", "results"}:
                    continue
                ent_counter[(kind, tok)] += 1
                if (kind, tok) not in ent_examples:
                    ent_examples[(kind, tok)] = {"file": rel, "line": ln, "quote": quote}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default=None)
    ap.add_argument("--max-entities", type=int, default=80)
    ap.add_argument("--max-relations", type=int, default=120)
    args = ap.parse_args()
    inp = Path(args.input)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    out = Path(args.out) if args.out else work / "extracted_candidates.json"

    files = []
    for p in sorted(inp.rglob("*")):
        if not p.is_file():
            continue
        if p.name in SKIP_NAMES or any(s in p.name.lower() for s in SKIP_PART):
            continue
        if p.suffix.lower() not in TEXT_EXT:
            continue
        if p.stat().st_size > 1_500_000:
            continue
        files.append({"path": str(p.relative_to(inp)), "abs": p})

    ent_counter = Counter()
    ent_examples = {}
    rel_candidates = []
    sources = []
    for f in files:
        text = dl.read_text(f["abs"]) or ""
        sources.append({"file": f["path"], "bytes": len(text.encode("utf-8")),
                        "lines": text.count("\n") + 1})
        if f["abs"].suffix.lower() == ".json":
            continue  # json handled as tables; prose from json is usually structured
        scan_text(f["path"], text, ent_counter, ent_examples, rel_candidates)

    tables = find_tables(inp, [{"path": f["path"], "sha256": dl.file_sha256(f["abs"], 16)} for f in files])
    entities = []
    for (kind, tok), count in ent_counter.most_common():
        if count < 1:
            continue
        ex = ent_examples[(kind, tok)]
        entities.append({"text": tok, "pattern": kind, "count": count,
                         "example": ex})
    # dedupe relation candidates by (head,type,tail)
    seen = set()
    rels = []
    for r in rel_candidates:
        key = (r["head"].lower(), r["type"], r["tail"].lower())
        if key in seen:
            continue
        seen.add(key)
        rels.append(r)

    result = {
        "note": "DRAFT candidates only — verify each quote against the file; never invent entities/relations.",
        "sources": sources,
        "tables": tables,
        "entity_candidates": entities[: args.max_entities],
        "relation_candidates": rels[: args.max_relations],
        "counts": {"files_scanned": len(sources), "entity_candidates": len(entities),
                   "relation_candidates": len(rels), "tables": len(tables)},
    }
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("scanned files:", len(sources), "| tables:", len(tables),
          "| entity candidates:", len(entities), "| relation candidates:", len(rels))
    if rels:
        print("sample relations:")
        for r in rels[:8]:
            print(f"  [{r['file']}:{r['line']}] {r['head']} --{r['type']}--> {r['tail']}  | {r['cue'][:70]}")
    if tables:
        print("tables:", [(t.get("file"), t.get("columns"), t.get("rows")) for t in tables[:5]])
    print("->", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
