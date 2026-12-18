#!/usr/bin/env python3
"""extract_materials.py - turn raw source files into a traceable candidate model.

Usage:
  python3 scripts/extract_materials.py --input /input --work /app/work [--write-skeleton]

This is the "structured intermediate representation" step: it NEVER invents
science, it only proposes nodes/edges/zones/numbers that a human or the agent
must confirm.  Every candidate carries `source` (file#Lx) and `evidence`
(the quoted line).  Writes <work>/extracted.json and, with --write-skeleton,
a draft <work>/canonical.draft.json that can be edited (never submitted as-is).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

DEVICE_WORDS = ("装置", "仪器", "设备", "泵", "阀", "管路", "管道", "反应器", "柱", "色谱",
                "质谱", "离心机", "培养箱", "显微镜", "检测器", "传感器", "温控", "加热",
                "冷却", "进样", "收集", "储液", "烧杯", "烧瓶", "电极", "探针", "腔",
                "模块", "单元", "收集器", "分离器", "混合器", "过滤", "膜", "光源",
                "pump", "valve", "column", "reactor", "detector", "sensor", "chamber",
                "module", "unit", "collector", "mixer", "filter", "membrane", "probe",
                "electrode", "centrifuge", "incubator", "microscope", "spectrometer")
STEP_WORDS = ("步骤", "先", "然后", "随后", "接着", "再", "最后", "第", "step", "first",
              "then", "next", "finally", "after")
STAGE_WORDS = ("阶段", "里程碑", "阶段目标", "phase", "stage", "milestone", "wp", "工作包",
               "任务", "技术路线", "研究内容")
FLOW_WORDS = ("进入", "流入", "流出", "连接", "接入", "经", "通过", "加入", "注入", "输入",
              "输出", "送至", "转移", "返回", "回流", "并行", "汇入", "分流", "供给",
              "→", "->", "flows", "into", "through", "to", "from", "feeds", "outputs")
NUM_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(%|°C|℃|min|h|s|mL|L|µL|μL|uL|mg|g|kg|"
                    r"rpm|kV|V|mA|MPa|kPa|Pa|Hz|nm|µm|μm|mm|cm|m|倍|小时|分钟|天|周|个月|"
                    r"年|次|个|份|人|万元|元)?")
DATE_RE = re.compile(r"(第\s*\d+\s*[-–~至]?\s*\d*\s*(周|月|季度|年)|Week\s*\d+|Month\s*\d+|"
                     r"Q[1-4]|W\d+)")


def slug(text, prefix, taken):
    base = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "-", str(text)).strip("-")[:28].lower()
    base = base or "item"
    cand = "%s-%s" % (prefix, base)
    i = 2
    while cand in taken:
        cand = "%s-%s-%d" % (prefix, base, i)
        i += 1
    taken.add(cand)
    return cand


def build_index(input_dir):
    files = core.material_files(input_dir)
    idx = []
    for row in files:
        if row["kind"] not in ("text", "pdf", "office", "svg"):
            continue
        p = Path(input_dir) / row["path"]
        text, how = core.load_text(p)
        if not text:
            continue
        idx.append({"path": row["path"], "text": text, "extractor": how,
                    "lines": text.splitlines(), "sha256": row["sha256"]})
    return idx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--write-skeleton", action="store_true")
    args = ap.parse_args()

    work = core.ensure_dir(args.work)
    idx = build_index(args.input)

    nodes, zones, edges, numbers, unresolved = [], [], [], [], []
    taken_n, taken_z, taken_e = set(), set(), set()
    last_node_by_file = {}

    for doc in idx:
        path = doc["path"]
        pending_stage = None
        for ln_no, raw in enumerate(doc["lines"], 1):
            line = raw.strip()
            if not line:
                continue
            ref = "%s#L%d" % (path, ln_no)
            # ---- zones / stages
            if re.match(r"^#{1,4}\s+", line) or re.search(r"(阶段|phase|stage|milestone|里程碑|工作包|WP\s*\d+)", line, re.I):
                title = re.sub(r"^#{1,4}\s+", "", line).strip(" :：")
                if len(title) <= 80 and re.search(r"(阶段|phase|stage|milestone|里程碑|工作包|WP|路线|步骤|流程|装置)", title, re.I):
                    zid = slug(title, "zone", taken_z)
                    zones.append({"id": zid, "label": title, "order": len(zones) + 1,
                                  "source": ref, "evidence": line[:200]})
            # ---- numbered steps
            m = re.match(r"^\s*(?:(\d+)[.)、]|第\s*([一二三四五六七八九十\d]+)\s*步|step\s*(\d+))\s*(.*)$",
                         line, re.I)
            if m and len(line) > 4:
                text = (m.group(4) or line).strip(" ：:;；")[:90]
                nid = slug(text, "step", taken_n)
                nodes.append({"id": nid, "label": text, "kind": "step",
                              "source": ref, "evidence": line[:240]})
                prev = last_node_by_file.get(path)
                if prev:
                    edges.append({"id": slug(prev["id"] + "-" + nid, "edge", taken_e),
                                  "source": prev["id"], "target": nid, "kind": "flow",
                                  "style": "arrow", "label": "", "source_ref": ref,
                                  "evidence": line[:200], "inferred_from": "sequence"})
                last_node_by_file[path] = nodes[-1]
                continue
            # ---- apparatus / device list items
            if any(w in line for w in DEVICE_WORDS) and len(line) <= 200:
                # split list items like "1) Pump A (10 mL/min)" / "- Valve V1"
                body = re.sub(r"^\s*[-*•]\s*", "", line).strip()
                if not body.startswith("#"):
                    nid = slug(body, "dev", taken_n)
                    nodes.append({"id": nid, "label": body[:60], "kind": "device",
                                  "source": ref, "evidence": line[:240],
                                  "detail": line[:240]})
                    if re.search(r"(泵|pump).*(阀|valve)|(阀|valve).*(泵|pump)", line, re.I):
                        pass
            # ---- explicit arrows "A -> B" / "A → B"
            for ma in re.finditer(r"([^\s,，;；。]{2,40})\s*(?:→|->|⇒|⟶)\s*([^\s,，;；。]{2,40})", line):
                a, b = ma.group(1).strip(), ma.group(2).strip()
                na, nb = slug(a, "dev", taken_n), slug(b, "dev", taken_n)
                if na not in {n["id"] for n in nodes}:
                    nodes.append({"id": na, "label": a, "kind": "device", "source": ref,
                                  "evidence": line[:240]})
                if nb not in {n["id"] for n in nodes}:
                    nodes.append({"id": nb, "label": b, "kind": "device", "source": ref,
                                  "evidence": line[:240]})
                edges.append({"id": slug(na + "-" + nb, "edge", taken_e), "source": na,
                              "target": nb, "kind": "flow", "style": "arrow",
                              "label": "", "source_ref": ref, "evidence": line[:200]})
            # ---- numbers with units (candidate encoding / spec values)
            for mn in NUM_RE.finditer(line):
                if mn.group(2):
                    numbers.append({"value": mn.group(1), "unit": mn.group(2),
                                    "source": ref, "evidence": line[:200],
                                    "context": line[:120]})
            for md in DATE_RE.finditer(line):
                numbers.append({"value": md.group(0), "unit": "time",
                                "source": ref, "evidence": line[:200], "context": line[:120]})

    # de-duplicate candidate nodes by label
    seen, uniq = set(), []
    for n in nodes:
        key = core.normalize_ws(n["label"])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(n)
    nodes = uniq[:80]
    ids = {n["id"] for n in nodes}
    edges = [e for e in edges if e["source"] in ids and e["target"] in ids
             and e["source"] != e["target"]][:120]
    zones = zones[:12]
    numbers = numbers[:120]

    if not nodes:
        unresolved.append({"what": "no entity candidates extracted",
                           "hint": "read materials manually; add nodes with source refs"})
    if not edges:
        unresolved.append({"what": "no connection candidates extracted",
                           "hint": "add edges from prose/arrows; never invent connections"})

    extracted = {
        "input_files": [{"path": d["path"], "sha256": d["sha256"],
                         "extractor": d["extractor"], "lines": len(d["lines"])}
                        for d in idx],
        "candidates": {"nodes": nodes, "edges": edges, "zones": zones,
                       "numbers": numbers},
        "unresolved": unresolved,
        "note": "Candidates are aids only. Confirm every label/connection against "
                "source lines before writing canonical.json.",
    }
    core.write_json(work / "extracted.json", extracted)

    if args.write_skeleton:
        title = "Untitled diagram"
        for d in idx:
            for ln in d["lines"][:10]:
                if ln.strip().startswith("#"):
                    title = ln.strip().lstrip("#").strip()
                    break
            if title != "Untitled diagram":
                break
        skeleton = {
            "case_id": "REPLACE-copy from case_digest.json",
            "diagram_type": "apparatus",
            "title": title,
            "subtitle": "",
            "layout": {"orientation": "landscape", "flow": "horizontal",
                       "theme": "scientific", "canvas_min": 1680},
            "zones": zones,
            "nodes": nodes,
            "edges": edges,
            "legend": [],
            "data_encoding": [],
            "annotations": [],
            "uncertainties": ["draft extracted automatically; verify every node and edge"],
            "provenance": [{"what": "draft", "how": "extract_materials.py"}],
        }
        core.write_json(work / "canonical.draft.json", skeleton)
        print("wrote", work / "canonical.draft.json")

    print("== extracted candidates ==")
    print("files  :", len(idx))
    print("nodes  :", len(nodes), "| edges:", len(edges), "| zones:", len(zones),
          "| numbers:", len(numbers))
    for n in nodes[:12]:
        print("  [%s] %-9s %-40s @ %s" % (n["id"][:10], n["kind"], n["label"][:40], n["source"]))
    for e in edges[:12]:
        print("  %s -> %s  (%s)" % (e["source"], e["target"], e.get("source_ref", "")))
    if unresolved:
        print("unresolved:", json.dumps(unresolved, ensure_ascii=False))
    print("wrote", work / "extracted.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
