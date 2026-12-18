#!/usr/bin/env python3
"""Validate reading.json and assemble deliverables for the figure-reading skill.

Reads  <work>/reading.json + inventory.json + tables.json (+ /input/case.json)
Writes <out>/reading_report.md, figures.json, tables.json, claims.json,
       evidence.json, run_notes.md, result.json (all UTF-8 text).

Exit 1 and write nothing when validation fails.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from imgio import image_info
from srclib import jdump, jload
from validate_result import validate_result

KIND_ZH = {
    "photograph": "照片", "schematic": "示意图", "line_plot": "折线图", "scatter": "散点图",
    "bar_chart": "柱状图", "box_plot": "箱线图", "histogram": "直方图", "spectrum": "光谱图",
    "micrograph": "显微图", "map": "地图/空间图", "heatmap": "热图", "mixed": "混合",
    "table": "表", "other": "其他",
}
CLAIM_ZH = {"direct_read": "图中/表中直接可读", "inferred": "合理推断", "cannot_determine": "无法确定"}


def esc(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def render_report(reading, inventory, tables_data, counts, status, warnings):
    case_id = reading.get("case_id")
    L = [f"# 科研图表解析报告 — {case_id}", "",
         "> 由 `research-figure-reading` Skill 生成；每个数值/结论附图片来源、表 id、面板/轴定位与读取方式。"
         "未给像素的图只列缺口，不构造点/轴/误差线。示例输出不代表任何正式案例答案。", "",
         "## 0. 结论摘要", ""]
    L.append(f"- 运行状态：`{status}`")
    L.append(f"- 图片 {counts['figures']} 张（要求 {len(inventory['scope'].get('required_images', []))}），"
             f"字面表 {counts['tables']} 个（要求 {len(inventory['scope'].get('required_table_ids', []))}），"
             f"结论 {counts['claims']} 条（直接可读 {counts['direct_read']}、推断 {counts['inferred']}、"
             f"无法确定 {counts['cannot_determine']}），未给对象 {counts['unprovided']} 个")
    domain = inventory["scope"].get("actual_scientific_domain") or (reading.get("domain") or "")
    if domain:
        L.append(f"- 实际材料领域：{esc(domain)}")
    L.append("")

    L += ["## 1. 必做对象覆盖", "", "### 1.1 实物图片清单", "",
          "| 要求文件 | 存在 | sha256 复核 | 已解析 | 图型 | 定量 |", "|---|---|---|---|---|---|"]
    fig_by = {f.get("source_id"): f for f in reading.get("figures", []) if isinstance(f, dict)}
    for r in inventory["scope"].get("required_images", []):
        f = fig_by.get(r["file"], {})
        L.append(f"| `{r['file']}` | {'✓' if r.get('exists') else '✗'} | "
                 f"{'✓' if r.get('sha_match') else ('—' if r.get('sha_match') is None else '✗')} | "
                 f"{'✓' if f else '✗'} | {esc(f.get('kind', ''))} | {f.get('quantitative', '')} |")
    L.append("")
    L += ["### 1.2 原表清单", "", "| 要求表 id | 材料中 | 已解析 | 行数 | 列数 |", "|---|---|---|---:|---:|"]
    tab_by = {str(t.get("table_id")): t for t in reading.get("tables", []) if isinstance(t, dict)}
    src_by = {t["table_id"]: t for t in tables_data.get("tables", [])}
    for tid in inventory["scope"].get("required_table_ids", []):
        t = tab_by.get(tid, {})
        s = src_by.get(tid, {})
        L.append(f"| `{tid}` | {'✓' if s.get('found') else '✗'} | {'✓' if t else '✗'} | "
                 f"{len(t.get('rows', []))} | {len(t.get('columns', []))} |")
    L.append("")
    if inventory.get("problems"):
        L.append("**输入问题（已记录，未当作完成）**：")
        for p in inventory["problems"]:
            L.append(f"- {esc(p)}")
        L.append("")

    L += ["## 2. 图片解析", ""]
    for i, f in enumerate(reading.get("figures", []), start=1):
        L.append(f"### 2.{i} {esc(f.get('figure_label', ''))} — `{esc(f.get('source_id'))}`")
        L.append("")
        L.append(f"- 图型：{esc(f.get('kind'))}（{KIND_ZH.get(f.get('kind'), '')}） · "
                 f"定量：{'是' if f.get('quantitative') else '否'} · 置信度：`{f.get('confidence', '')}`")
        L.append(f"- 文件 sha256：`{f.get('sha256')}`")
        if f.get("quantitative") is False:
            L.append(f"- 非定量原因：{esc(f.get('not_quantitative_reason', ''))}")
        if f.get("axes"):
            L.append("- 坐标轴：")
            for ax in f["axes"]:
                unit = ax.get("unit") or ""
                ustat = ax.get("unit_status")
                L.append(f"  - `{esc(ax.get('name', ''))}`：{esc(ax.get('label', ''))}；"
                         f"scale={esc(ax.get('scale', ''))}；单位={esc(unit) if unit else '（未标注）'}"
                         f"（{esc(ustat)}）"
                         + (f"；刻度步长={esc(ax.get('tick_step'))}" if ax.get("tick_step") else "")
                         + (f"；{esc(ax.get('note'))}" if ax.get("note") else ""))
        if f.get("series"):
            L.append("- 系列/数据点：")
            for s in f["series"]:
                L.append(f"  - **{esc(s.get('name') or s.get('label'))}**"
                         + (f"（图例：{esc(s.get('legend'))}）" if s.get("legend") else ""))
                if s.get("trend"):
                    L.append(f"    - 趋势：{esc(s['trend'])}")
                if s.get("value") is not None:
                    L.append(f"    - 值：{esc(s['value'])}")
                for pt in s.get("points") or []:
                    evd = pt.get("evidence") or {}
                    bits = []
                    if "x" in pt:
                        bits.append(f"x={pt['x']:g}" + (f"±{pt['x_error']:g}" if pt.get("x_error") is not None else ""))
                    if "y" in pt:
                        bits.append(f"y={pt['y']:g}" + (f"±{pt['y_error']:g}" if pt.get("y_error") is not None else ""))
                    if "value" in pt and "y" not in pt:
                        bits.append(f"value={pt['value']:g}")
                    if pt.get("note"):
                        bits.append(esc(pt["note"]))
                    L.append(f"    - {'，'.join(bits)}（{esc(evd.get('method'))}；{esc(evd.get('location'))}）")
        if f.get("features"):
            L.append("- 可读特征：")
            for ft in f["features"]:
                evd = ft.get("evidence") or {}
                L.append(f"  - {esc(ft.get('name'))}：{esc(ft.get('value') or ft.get('description'))}"
                         + (f" {esc(ft.get('unit', ''))}" if ft.get("unit") else "")
                         + f"（{esc(evd.get('location', ''))}）"
                         + (f" — {esc(ft.get('note'))}" if ft.get("note") else ""))
        L.append(f"- 定性解读：{esc(f.get('qualitative_reading', ''))}")
        if f.get("evidence"):
            L.append("- 读取依据：")
            for e in f["evidence"]:
                L.append(f"  - {esc(e.get('location', ''))}：{esc(e.get('what', ''))}")
        if f.get("limitations"):
            L.append("- 限制：")
            for lm in f["limitations"]:
                L.append(f"  - {esc(lm)}")
        L.append("")

    L += ["## 3. 原表（字面保留）", ""]
    for i, t in enumerate(reading.get("tables", []), start=1):
        L.append(f"### 3.{i} `{t.get('table_id')}`" + (f" — {esc(t.get('caption_or_source', t.get('caption', '')))}"))
        L.append("")
        cols = t.get("columns") or []
        if cols:
            L.append("| " + " | ".join(esc(c) for c in cols) + " |")
            L.append("|" + "|".join(["---"] * len(cols)) + "|")
            for r in t.get("rows", []):
                L.append("| " + " | ".join(esc(c) for c in r) + " |")
            L.append("")
        elif t.get("literal_text"):
            L.append("```text")
            L.append(str(t["literal_text"]))
            L.append("```")
            L.append("")
        if t.get("units"):
            L.append(f"- 单位：{esc(t['units'])}")
        if t.get("notes"):
            L.append(f"- 备注：{esc(t['notes'])}")
        L.append("")

    L += ["## 4. 关键结论与证据", "", "| 结论 | 类型 | 来源 | 定位 | 读取方式 | 依据 |", "|---|---|---|---|---|---|"]
    for c in reading.get("claims", []):
        basis = c.get("basis") or c.get("why_not") or c.get("quote") or c.get("evidence") or ""
        L.append(f"| {esc(c.get('claim'))} | {CLAIM_ZH.get(c.get('kind'), c.get('kind'))} | "
                 f"`{esc(c.get('source_id'))}` | {esc(c.get('location'))} | "
                 f"{esc(c.get('reading_method', c.get('kind', '')))} | {esc(basis)[:300]} |")
    L.append("")

    L += ["## 5. 未提供像素/材料的对象（缺口，不构造）", ""]
    if reading.get("unprovided_figures"):
        for u in reading["unprovided_figures"]:
            L.append(f"- {esc(u.get('figure'))}：{esc(u.get('reason'))}")
    else:
        L.append("（无 / 未记录）")
    L.append("")

    L += ["## 6. 不确定性与限制", ""]
    if reading.get("uncertainties"):
        for u in reading["uncertainties"]:
            L.append(f"- {esc(u)}")
    else:
        L.append("- 未记录额外不确定性（不代表不存在）。")
    L.append("")
    if warnings:
        L.append("校验警告（非阻断）：")
        for w in warnings:
            L.append(f"- {esc(w)}")
        L.append("")

    L += ["## 7. 运行记录", "",
          "- 流程：probe_env → discover_input → tables → figure_tools/calibrate 读数 → "
          "Agent 写 reading.json → validate_result → build_result。",
          "- 像素校准时记录刻度像素与数值（`calibrate.py`），数值标为近似；无法读出时写 `cannot_determine`。",
          "- 产物：`reading_report.md`、`figures.json`、`tables.json`、`claims.json`、`evidence.json`、"
          "`run_notes.md`、`result.json`。", ""]
    return "\n".join(L)


def compute_status(reading, inventory, tables_data):
    enum = inventory.get("contract_status_enum") or ["ok", "partial", "failed"]
    ok_v, partial_v, fail_v = enum[0], enum[1], enum[2]
    insufficient_v = enum[2] if len(enum) > 2 and "insufficient" in enum[2] else partial_v
    base = ok_v
    if inventory.get("problems"):
        base = partial_v
    scope = inventory.get("scope", {})
    if not scope.get("required_images") and not scope.get("required_table_ids"):
        base = partial_v
    if not inventory.get("files") or not inventory.get("case_json"):
        base = fail_v
    found_tables = {t["table_id"] for t in tables_data.get("tables", []) if t.get("found")}
    if any(t not in found_tables for t in scope.get("required_table_ids", [])):
        base = partial_v
    rank = {ok_v: 0, partial_v: 1, insufficient_v: 1, fail_v: 2}
    asked = reading.get("status")
    if asked in rank and rank[asked] > rank.get(base, 0):
        base = asked
    return base


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--input", default="/input")
    a = ap.parse_args()
    work, out, inp = Path(a.work), Path(a.out), Path(a.input)
    out.mkdir(parents=True, exist_ok=True)

    reading = jload(work / "reading.json")
    if reading is None:
        raise SystemExit(f"missing {work / 'reading.json'} (agent must write it after reading figures/tables)")
    inventory = jload(work / "inventory.json") or {}
    tables_data = jload(work / "tables.json") or {}
    case = jload(inp / "case.json") if (inp / "case.json").exists() else None
    if isinstance(case, dict) and not reading.get("case_id") and case.get("case_id"):
        reading["case_id"] = case["case_id"]

    errors, warnings = validate_result(reading, inventory, tables_data, case)
    if errors:
        for w in warnings:
            print("WARN", w)
        for e in errors:
            print("ERROR", e)
        print(f"BUILD REFUSED: {len(errors)} validation errors")
        raise SystemExit(1)

    case_id = reading.get("case_id")
    status = compute_status(reading, inventory, tables_data)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    claims = reading.get("claims", [])
    counts = {"figures": len(reading.get("figures", [])), "tables": len(reading.get("tables", [])),
              "claims": len(claims), "unprovided": len(reading.get("unprovided_figures", [])),
              "direct_read": sum(1 for c in claims if c.get("kind") == "direct_read"),
              "inferred": sum(1 for c in claims if c.get("kind") == "inferred"),
              "cannot_determine": sum(1 for c in claims if c.get("kind") == "cannot_determine")}

    report = render_report(reading, inventory, tables_data, counts, status, warnings)

    img_sources = []
    for f in reading.get("figures", []):
        info = {"source_id": f.get("source_id"), "sha256": f.get("sha256"),
                "figure_label": f.get("figure_label"), "kind": f.get("kind"),
                "quantitative": f.get("quantitative"), "confidence": f.get("confidence")}
        try:
            p = inp / f["source_id"]
            if p.exists() and p.suffix.lower() != ".svg":
                im = image_info(p)
                info.update(width=im.get("width"), height=im.get("height"), format=im.get("format"))
        except Exception:
            pass
        img_sources.append(info)
    table_sources = [{"table_id": t.get("table_id"), "source_file": None} for t in reading.get("tables", [])]
    for ts in table_sources:
        for st in tables_data.get("tables", []):
            if st.get("table_id") == ts["table_id"]:
                ts["source_file"] = st.get("file")
                ts["json_path"] = st.get("json_path")

    evidence = {
        "case_id": case_id, "generated_at": now,
        "images": img_sources,
        "tables": table_sources,
        "claims": [{"claim_id": c.get("claim_id"), "kind": c.get("kind"), "source_id": c.get("source_id"),
                    "location": c.get("location"), "quote": c.get("quote"),
                    "reading_method": c.get("reading_method")} for c in claims],
        "scope": inventory.get("scope"),
        "input_problems": inventory.get("problems", []),
    }
    figures_doc = {"case_id": case_id, "generated_at": now, "required_images": inventory.get("scope", {}).get("required_images", []),
                   "figures": reading.get("figures", [])}
    tables_doc = {"case_id": case_id, "generated_at": now,
                  "required_table_ids": inventory.get("scope", {}).get("required_table_ids", []),
                  "tables": reading.get("tables", [])}
    claims_doc = {"case_id": case_id, "generated_at": now, "claims": claims,
                  "unprovided_figures": reading.get("unprovided_figures", []),
                  "uncertainties": reading.get("uncertainties", [])}

    result = {
        "case_id": case_id,
        "status": status,
        "skill": "research-figure-reading",
        "generated_at": now,
        "result": {
            "domain": inventory.get("scope", {}).get("actual_scientific_domain") or (case or {}).get("domain"),
            "summary": counts,
            "figures": reading.get("figures", []),
            "tables": reading.get("tables", []),
            "report": "reading_report.md",
        },
        "claims": claims,
        "uncertainties": reading.get("uncertainties", []),
        "unprovided_figures": reading.get("unprovided_figures", []),
        "artifacts": {"report": "reading_report.md", "figures": "figures.json", "tables": "tables.json",
                      "claims": "claims.json", "evidence": "evidence.json", "run_notes": "run_notes.md"},
    }
    contract = (case or {}).get("output_contract") or {}
    if isinstance(contract, dict):
        extra = reading.get("contract_fields") or {}
        for key in contract:
            if key in result:
                continue
            if key in extra:
                result[key] = extra[key]
            elif key in ("figures", "images"):
                result[key] = reading.get("figures", [])
            elif key in ("tables",):
                result[key] = reading.get("tables", [])
            elif key in ("report", "report_path", "reading_report"):
                result[key] = "reading_report.md"
            elif key in ("evidence", "sources"):
                result[key] = evidence
            else:
                result[key] = {"note": "not separately provided by this skill; see reading_report.md and figures.json",
                               "contract_key": key}

    jdump(out / "figures.json", figures_doc)
    jdump(out / "tables.json", tables_doc)
    jdump(out / "claims.json", claims_doc)
    jdump(out / "evidence.json", evidence)
    jdump(out / "result.json", result)
    (out / "reading_report.md").write_text(report + "\n", encoding="utf-8")

    notes = [
        f"# run_notes — {case_id}", "",
        f"- generated_at: {now}",
        "- skill: research-figure-reading",
        f"- status: {status}",
        f"- figures: {counts['figures']}; tables: {counts['tables']}; claims: {counts['claims']} "
        f"(direct_read={counts['direct_read']}, inferred={counts['inferred']}, cannot_determine={counts['cannot_determine']})",
        f"- unprovided_figures: {counts['unprovided']}",
        f"- validation: PASS; warnings={len(warnings)}",
        f"- input_problems: {len(inventory.get('problems', []))}",
    ]
    for w in warnings:
        notes.append(f"- warning: {w}")
    for p in inventory.get("problems", []):
        notes.append(f"- input_problem: {p}")
    missing_tables = [t["table_id"] for t in tables_data.get("tables", []) if not t.get("found")]
    for m in missing_tables:
        notes.append(f"- missing_table: {m}")
    notes += ["", "## files", ""] + [f"- {p.name}" for p in sorted(out.iterdir()) if p.is_file()]
    (out / "run_notes.md").write_text("\n".join(notes) + "\n", encoding="utf-8")

    print(f"CASE_ID {case_id}")
    print(f"STATUS {status}")
    print("COUNTS", json.dumps(counts, ensure_ascii=False))
    print("WARNINGS", len(warnings))
    print("WROTE", out)


if __name__ == "__main__":
    main()
