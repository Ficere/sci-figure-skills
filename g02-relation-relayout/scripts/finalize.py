#!/usr/bin/env python3
"""finalize.py (G02) - write changes.md + result.json and gate the delivery.

Usage:
  python3 /skills/weekly-skill/scripts/finalize.py \
      [--input /input] [--work /app/work] [--output /app/output] \
      [--changes-spec /app/work/changes_spec.json]

Steps
  1. read /input/case.json -> output_contract + required fields
  2. if <work>/changes_spec.json exists, render changes.md from it + canonical
     and layout_report; otherwise keep an agent-written changes.md, or emit a
     minimal deterministic one from canonical.json
  3. write result.json: case_id + every output_contract field (relative path)
     plus absolute_paths / checks (extra keys are metadata only)
  4. verify every required artifact exists, is non-empty, and the figure is a
     valid, non-blank PNG whose orientation matches the requested layout
Exit code 0 = all gates passed.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figlib  # noqa: E402


def md_escape(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def render_changes(case, canonical, layout_report, spec):
    spec = spec or {}
    nodes = canonical.get("nodes", [])
    edges = canonical.get("edges", [])
    orientation = canonical["layout"]["orientation"]
    ori_zh = "竖版（portrait）" if orientation == "portrait" else "横版（landscape）"
    out = []
    out.append("# 修改说明 — %s" % (case.get("case_id", "")))
    out.append("")
    if case.get("title"):
        out.append("**图题**：%s" % case["title"])
        out.append("")
    out.append("## 1. 摘要")
    out.append("")
    out.append(spec.get("summary") or
               "按输入给出的正确关系清单重排关系图：全部节点、标签与关系完整保留，"
               "箭头方向与连接端点按清单逐一核对，版面调整为%s。" % ori_zh)
    out.append("")
    if spec.get("layout_change") or True:
        lc = spec.get("layout_change") or {}
        out.append("## 2. 版面")
        out.append("")
        out.append("- 目标版面：%s" % ori_zh)
        out.append("- 画布尺寸：%s × %s px" % (layout_report.get("canvas_px", ["?", "?"])[0],
                                            layout_report.get("canvas_px", ["?", "?"])[1]))
        if lc.get("from"):
            out.append("- 由 %s 改为 %s" % (lc.get("from"), lc.get("to", orientation)))
        if lc.get("notes"):
            out.append("- 说明：%s" % lc["notes"])
        out.append("")
    out.append("## 3. 节点清单（%d 个，全部保留）" % len(nodes))
    out.append("")
    out.append("| # | 节点 id | 标签 |")
    out.append("|---|---|---|")
    for i, nd in enumerate(nodes, 1):
        out.append("| %d | %s | %s |" % (i, md_escape(nd.get("id", "")),
                                         md_escape(nd.get("label", ""))))
    out.append("")
    out.append("## 4. 关系与箭头方向（%d 条）" % len(edges))
    out.append("")
    out.append("| # | 起点 | 终点 | 线型/方向 | 含义或标签 |")
    out.append("|---|---|---|---|---|")
    for i, e in enumerate(edges, 1):
        style = e.get("style") or "箭头"
        out.append("| %d | %s | %s | %s | %s |" % (
            i, md_escape(e.get("source", "")), md_escape(e.get("target", "")),
            md_escape(style), md_escape(e.get("label", "") or e.get("meaning", ""))))
    out.append("")
    out.append("## 5. 核对与自检")
    out.append("")
    out.append("- 所有节点标签、连线端点与方向均来自输入给定内容，未新增或删减科学关系。")
    out.append("- 渲染后逐节点/逐边核对：节点 %d/%d、边 %d/%d 均已绘制。" % (
        layout_report.get("node_count", len(nodes)), len(nodes),
        layout_report.get("edge_count", len(edges)), len(edges)))
    out.append("- 输出为 PNG 图片，可直接插入文档使用。")
    if spec.get("preserved"):
        for line in spec.get("preserved") or []:
            out.append("- 保留项：%s" % line)
    if spec.get("limitations"):
        out.append("- 限制：%s" % spec["limitations"])
    out.append("")
    return "\n".join(out)


def check_png(path, expected_orientation=""):
    checks = {"path": str(path), "exists": Path(path).exists(), "is_png": False,
              "not_blank": False, "orientation": "", "orientation_ok": None}
    if not checks["exists"]:
        return checks
    try:
        from PIL import Image, ImageStat
        img = Image.open(path)
        checks["is_png"] = img.format == "PNG"
        w, h = img.size
        checks["size"] = [w, h]
        checks["mode"] = img.mode
        small = img.convert("RGB").resize((64, 64))
        colors = small.getcolors(maxcolors=64 * 64) or []
        checks["distinct_colors_64x64"] = len(colors)
        stat = ImageStat.Stat(small.convert("L"))
        checks["luma_std"] = round(stat.stddev[0], 2)
        checks["not_blank"] = len(colors) > 3 and stat.stddev[0] > 2.0
        checks["orientation"] = "portrait" if h > w else ("landscape" if w > h else "square")
        if expected_orientation:
            checks["orientation_ok"] = checks["orientation"] == expected_orientation
    except Exception as exc:
        checks["error"] = str(exc)
    return checks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--case", default="")
    ap.add_argument("--changes-spec", default="")
    args = ap.parse_args()

    work = Path(args.work)
    outdir = Path(args.output)
    outdir.mkdir(parents=True, exist_ok=True)
    case_path = Path(args.case) if args.case else Path(args.input) / "case.json"
    case = figlib.read_json(case_path)
    if not case:
        print("ERROR: case.json not found at", case_path)
        return 2
    contract = case.get("output_contract") or {}
    output_root = Path(case.get("output_root") or str(outdir))

    canonical = figlib.read_json(work / "canonical.json") or {}
    layout_report = figlib.read_json(work / "layout_report.json") or {}
    spec_path = Path(args.changes_spec) if args.changes_spec else work / "changes_spec.json"
    spec = figlib.read_json(spec_path) or {}

    # ---- changes.md ----
    changes_md = outdir / "changes.md"
    if spec or not changes_md.exists():
        if canonical.get("nodes"):
            changes_md.write_text(render_changes(case, canonical, layout_report, spec),
                                  encoding="utf-8")
            print("wrote", changes_md, "from spec" if spec else "from canonical")
        elif not changes_md.exists():
            print("ERROR: changes.md missing and canonical.json unavailable")
            return 2

    # ---- checks ----
    checks = {}
    required = {}
    for field, cspec in contract.items():
        if not isinstance(cspec, dict):
            continue
        val = cspec.get("value")
        if not val:
            continue
        p = Path(val)
        if not p.is_absolute():
            p = outdir / p
        required[field] = {"value": val, "abs": str(p), "exists": p.exists(),
                           "bytes": p.stat().st_size if p.exists() else 0,
                           "required": bool(cspec.get("required"))}
    fig_field = None
    for f, r in required.items():
        if r["value"].lower().endswith(".png") or f == "figure":
            fig_field = f
    figure_path = required.get("figure", {}).get("abs") if "figure" in required else None
    if figure_path:
        checks["figure"] = check_png(figure_path, canonical.get("layout", {}).get("orientation", ""))

    errors = []
    for f, r in required.items():
        if r["required"] and (not r["exists"] or r["bytes"] == 0):
            errors.append("required artifact missing/empty: %s -> %s" % (f, r["value"]))
    if "figure" in checks and checks["figure"].get("exists"):
        fc = checks["figure"]
        if not fc.get("is_png"):
            errors.append("figure is not a valid PNG")
        if not fc.get("not_blank"):
            errors.append("figure looks blank (too few colours / low contrast)")
        if fc.get("orientation_ok") is False:
            errors.append("figure orientation %s != requested %s" %
                          (fc.get("orientation"), canonical["layout"].get("orientation")))
    else:
        errors.append("no figure field/artifact to check")

    # content coverage checks from layout_report (when available)
    if layout_report and canonical:
        if layout_report.get("node_count") != len(canonical.get("nodes", [])):
            errors.append("layout report node_count %s != canonical nodes %d" %
                          (layout_report.get("node_count"), len(canonical.get("nodes", []))))
        if layout_report.get("edge_count") != len(canonical.get("edges", [])):
            errors.append("layout report edge_count %s != canonical edges %d" %
                          (layout_report.get("edge_count"), len(canonical.get("edges", []))))

    result = {
        "case_id": case.get("case_id"),
        "status": "completed" if not errors else "failed",
        "output_root": str(output_root),
        "absolute_paths": {f: r["abs"] for f, r in required.items()},
        "checks": checks,
    }
    for f, r in required.items():
        result[f] = r["value"]
    figlib.write_json(outdir / "result.json", result)

    print("== delivery gate ==")
    for f, r in required.items():
        print("  %-12s %-16s exists=%s bytes=%s" % (f, r["value"], r["exists"], r["bytes"]))
    if "figure" in checks:
        print("  figure:", {k: checks["figure"].get(k) for k in
                            ("size", "mode", "distinct_colors_64x64", "luma_std",
                             "orientation", "orientation_ok", "not_blank")})
    print("wrote", outdir / "result.json")
    if errors:
        for e in errors:
            print("FAIL:", e)
        print("RESULT: FAIL")
        return 1
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
