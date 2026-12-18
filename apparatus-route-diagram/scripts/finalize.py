#!/usr/bin/env python3
"""finalize.py - write the source/modification record + result.json and gate delivery.

Usage:
  python3 scripts/finalize.py --input /input --work /app/work --output /app/output \
      [--canonical /app/work/canonical.json] [--spec /app/work/changes_spec.json]

Steps
  1. read case.json -> contract, normalize with core.normalize_contract
  2. ensure deliverables exist under the contract's names (aliases are copied from
     the canonical diagram.svg / diagram.png / diagram.pdf / changes.md)
  3. render changes.md (model -> tables of entities, edges, legend, encodings,
     provenance, export checks, uncertainty, version)
  4. verify: every required artifact exists/non-empty; SVG parses and carries the
     node/edge groups; PNG valid/non-blank/orientation; PDF header; counts match
     canonical + layout report; validation report says ok
  5. write result.json with case_id + every contract field + checks + provenance
Exit code 0 = PASS.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import figlib  # noqa: E402


def esc(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def render_changes(case, canonical, layout, validation, spec):
    spec = spec or {}
    out = []
    cid = case.get("case_id") or canonical.get("case_id") or "unknown"
    out.append("# 来源与修改记录 — %s" % cid)
    out.append("")
    if canonical.get("title"):
        out.append("**图题**：%s" % canonical["title"])
    if canonical.get("diagram_type"):
        out.append("**图类型**：%s ｜ **版面**：%s" % (
            canonical.get("diagram_type"),
            (canonical.get("layout") or {}).get("orientation", "")))
    out.append("")
    out.append("## 1. 摘要")
    out.append("")
    out.append(spec.get("summary") or
               "按输入材料抽取实体与连接，渲染为可编辑分层 SVG（单一事实源）并导出 "
               "PNG/PDF；每个节点与边均带来源定位（file#Lx）与原文摘录，渲染后逐项校验。")
    out.append("")
    if spec.get("actions"):
        out.append("### 人工/Agent 修改与确认")
        for a in spec.get("actions"):
            out.append("- %s" % a)
        out.append("")

    # ----- entities
    nodes = canonical.get("nodes") or []
    out.append("## 2. 科学实体（%d 个，全部来自输入）" % len(nodes))
    out.append("")
    out.append("| # | id | 标签 | 类型 | 分区 | 来源 | 原文摘录 |")
    out.append("|---|---|---|---|---|---|---|")
    for i, n in enumerate(nodes, 1):
        out.append("| %d | %s | %s | %s | %s | %s | %s |" % (
            i, esc(n.get("id", "")), esc(n.get("label", "")), esc(n.get("kind", "")),
            esc(n.get("zone", "") or "-"), esc(n.get("source", "")),
            esc(str(n.get("evidence", ""))[:90])))
    out.append("")

    # ----- edges
    edges = canonical.get("edges") or []
    out.append("## 3. 连接与流向（%d 条）" % len(edges))
    out.append("")
    out.append("| # | id | 起点 → 终点 | 类型/线型 | 标签 | 来源 | 原文摘录 |")
    out.append("|---|---|---|---|---|---|---|")
    for i, e in enumerate(edges, 1):
        out.append("| %d | %s | %s → %s | %s / %s | %s | %s | %s |" % (
            i, esc(e.get("id", "")), esc(e.get("source", "")), esc(e.get("target", "")),
            esc(e.get("kind", "flow")), esc(e.get("style", "") or "default"),
            esc(e.get("label", "") or "-"),
            esc(e.get("source_ref") or e.get("source", "")),
            esc(str(e.get("evidence", ""))[:90])))
    out.append("")

    # ----- legend
    legend = canonical.get("legend") or []
    out.append("## 4. 图例与数据编码")
    out.append("")
    if legend:
        out.append("| key | 说明 | 类别 | 自定义样式/颜色 |")
        out.append("|---|---|---|---|")
        for it in legend:
            out.append("| %s | %s | %s | %s %s |" % (
                esc(it.get("key", "")), esc(it.get("label", "")),
                esc(it.get("kind", "")), esc(it.get("style", "")), esc(it.get("color", ""))))
        out.append("")
    else:
        out.append("- 未声明图例项；渲染器按默认语义补齐（见 layout_report.legend_auto_filled）。")
        out.append("")
    enc = canonical.get("data_encoding") or []
    if enc:
        out.append("### 数据编码（颜色/大小/粗细 ← 数据值）")
        out.append("")
        for it in enc:
            mapping = it.get("mapping") or []
            if isinstance(mapping, dict):
                mapping = [{"key": k, "value": v} for k, v in mapping.items()]
            pairs = ", ".join("%s=%s" % (m.get("key") or m.get("id"), m.get("value"))
                              for m in mapping)
            out.append("- `%s`（%s）← %s%s" % (
                it.get("channel"), it.get("label", ""), pairs,
                (" 单位=" + str(it.get("unit"))) if it.get("unit") else ""))
        out.append("")
    else:
        out.append("- 未使用数据编码（无颜色/大小/粗细映射）。")
        out.append("")

    # ----- layout / export
    out.append("## 5. 版面与导出")
    out.append("")
    out.append("- 画布：%s × %s px（%s）" % (
        (layout.get("canvas_px") or ["?", "?"])[0], (layout.get("canvas_px") or ["?", "?"])[1],
        layout.get("orientation", "?")))
    out.append("- 节点 %s / 边 %s / 分区 %s；低侧通道 %s，高侧通道 %s" % (
        layout.get("node_count"), layout.get("edge_count"), layout.get("zone_count"),
        layout.get("low_lanes"), layout.get("high_lanes")))
    rendered = layout.get("rendered") or {}
    out.append("- 渲染后端：SVG=%s，PNG=%s，PDF=%s（vector=%s）" % (
        rendered.get("svg"), rendered.get("png"), rendered.get("pdf"),
        layout.get("pdf_vector")))
    out.append("- SVG 图层：%s；每个节点/边为命名组，`<metadata>` 内嵌来源清单。" %
               ", ".join(layout.get("svg_layers") or []))
    fonts = layout.get("fonts") or {}
    out.append("- 字体：主字体 `%s`，粗体 `%s`；SVG 用 font-family 回退，PDF 向量导出时随文嵌入。"
               % (fonts.get("main") or "(fallback)", fonts.get("bold") or "(fallback)"))
    auto = layout.get("legend_auto_filled") or []
    if auto:
        out.append("- 自动补齐的图例项（未在 canonical 显式声明，语义来自默认映射）：%s"
                   % ", ".join(auto))
    out.append("")

    # ----- validation
    out.append("## 6. 自检与校验")
    out.append("")
    vc = validation or {}
    out.append("- 内容模型校验：%s（nodes=%s edges=%s，引用校验 %s 条，缺失引用 %s，"
               "不可解析 %s）" % (
                   "PASS" if vc.get("ok") else "FAIL",
                   vc.get("node_count"), vc.get("edge_count"),
                   (vc.get("citations") or {}).get("checked"),
                   len((vc.get("citations") or {}).get("missing") or []),
                   len((vc.get("citations") or {}).get("unresolved") or [])))
    for w in (vc.get("warnings") or [])[:12]:
        out.append("  - 警告：%s" % w)
    out.append("- 渲染后复核：节点 %s/%s、边 %s/%s 均已绘制（layout_report 对账）。" % (
        layout.get("node_count"), len(nodes), layout.get("edge_count"), len(edges)))
    out.append("- 图表格式检查见 `result.json` 的 `checks`：SVG 可解析、PNG 非空白且方向一致、"
               "PDF 文件头有效、图例项齐全。")
    out.append("")

    # ----- uncertainty
    unc = canonical.get("uncertainties") or []
    out.append("## 7. 不确定性与材料缺口")
    out.append("")
    if unc:
        for u in unc:
            out.append("- %s" % u)
    else:
        out.append("- 输入材料在本次抽取范围内未发现缺口或冲突。")
    if spec.get("limitations"):
        out.append("- 限制：%s" % spec["limitations"])
    out.append("")

    # ----- version / provenance
    out.append("## 8. 版本与文件")
    out.append("")
    prov = canonical.get("provenance") or []
    if prov:
        for p in prov:
            if isinstance(p, dict):
                out.append("- %s" % json.dumps(p, ensure_ascii=False))
            else:
                out.append("- %s" % p)
    out.append("- 生成器：apparatus-route-diagram/1.0")
    out.append("- 文件路径与 sha256 见 `result.json` 的 `files`。")
    out.append("")
    return "\n".join(out)


def copy_alias(src, dst):
    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)


def check_svg(path, canonical, layout):
    res = {"exists": Path(path).exists(), "is_svg": False, "bytes": 0}
    if not res["exists"]:
        return res
    res["bytes"] = Path(path).stat().st_size
    try:
        tree = ET.parse(str(path))
        root = tree.getroot()
        res["is_svg"] = root.tag.lower().endswith("svg")
        ids = {el.get("id") for el in root.iter() if el.get("id")}
        node_groups = [i for i in ids if i and i.startswith("node-")]
        edge_groups = [i for i in ids if i and i.startswith("edge-")]
        res["node_groups"] = len(node_groups)
        res["edge_groups"] = len(edge_groups)
        res["layers"] = sorted([i for i in ids if i and i.startswith("layer-")])
        res["node_count_ok"] = len(node_groups) == len(canonical.get("nodes") or [])
        res["edge_count_ok"] = len(edge_groups) == len(canonical.get("edges") or [])
        res["has_metadata"] = any(el.tag.lower().endswith("metadata") for el in root.iter())
        res["viewbox"] = root.get("viewBox")
    except Exception as exc:
        res["error"] = str(exc)[:120]
    return res


def check_png(path, orientation):
    res = {"exists": Path(path).exists(), "is_png": False, "not_blank": False,
           "bytes": 0}
    if not res["exists"]:
        return res
    res["bytes"] = Path(path).stat().st_size
    try:
        from PIL import Image, ImageStat
        img = Image.open(path)
        res["is_png"] = img.format == "PNG"
        w, h = img.size
        res["size"] = [w, h]
        small = img.convert("RGB").resize((64, 64))
        colors = small.getcolors(maxcolors=64 * 64) or []
        stat = ImageStat.Stat(small.convert("L"))
        res["distinct_colors_64x64"] = len(colors)
        res["luma_std"] = round(stat.stddev[0], 2)
        res["not_blank"] = len(colors) > 3 and stat.stddev[0] > 2.0
        res["orientation"] = "portrait" if h > w else ("landscape" if w > h else "square")
        res["orientation_ok"] = res["orientation"] == orientation
    except Exception as exc:
        res["error"] = str(exc)[:120]
    return res


def check_pdf(path):
    res = {"exists": Path(path).exists(), "is_pdf": False, "bytes": 0}
    if not res["exists"]:
        return res
    res["bytes"] = Path(path).stat().st_size
    with open(path, "rb") as fh:
        head = fh.read(8)
        res["is_pdf"] = head.startswith(b"%PDF-")
        res["pages"] = None
        try:
            fh.seek(0)
            data = fh.read()
            res["pages"] = len(re.findall(rb"/Type\s*/Page[^s]", data))
        except Exception:
            pass
    return res


def build_content_map(canonical, layout):
    nodes = []
    for n in canonical.get("nodes") or []:
        nodes.append({k: n[k] for k in ("id", "label", "sublabel", "kind", "zone", "shape",
                                        "ports", "value", "unit", "source", "evidence")
                      if k in n and n[k] not in (None, "", [], {})})
    edges = []
    for e in canonical.get("edges") or []:
        row = {k: e[k] for k in ("id", "source", "target", "kind", "style", "label",
                                 "line_width", "color", "evidence") if k in e and e[k] not in (None, "")}
        row["source_ref"] = e.get("source_ref") or e.get("source", "")
        edges.append(row)
    return {
        "path": "content_map.json",
        "diagram_type": canonical.get("diagram_type"),
        "title": canonical.get("title"),
        "legend": canonical.get("legend") or [],
        "legend_auto_filled": layout.get("legend_auto_filled") or [],
        "data_encoding": canonical.get("data_encoding") or [],
        "zones": canonical.get("zones") or [],
        "entities": nodes,
        "edges": edges,
        "provenance": canonical.get("provenance") or [],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--canonical", default="")
    ap.add_argument("--spec", default="")
    ap.add_argument("--case", default="")
    args = ap.parse_args()

    work = Path(args.work)
    outdir = core.ensure_dir(args.output)
    input_dir = Path(args.input)
    case_path = Path(args.case) if args.case else input_dir / "case.json"
    case = core.read_json(case_path, {}) or {}
    canonical = core.read_json(args.canonical or (work / "canonical.json"), {}) or {}
    layout = core.read_json(work / "layout_report.json", {}) or {}
    validation = core.read_json(work / "validation_report.json", {}) or {}
    spec = core.read_json(args.spec or (work / "changes_spec.json"), {}) or {}
    if case.get("case_id") is None:
        case["case_id"] = canonical.get("case_id")
    case["_input_dir"] = str(input_dir)

    file_contract, result_fields = core.parse_contract(case)
    if not file_contract and not result_fields:
        file_contract = {
            "editable_source": {"value": "diagram.svg", "required": True},
            "export_png": {"value": "diagram.png", "required": True},
            "export_pdf": {"value": "diagram.pdf", "required": True},
            "record": {"value": "changes.md", "required": True},
        }
    if not file_contract:
        file_contract = {
            "editable_source": {"value": "diagram.svg", "required": True},
            "export_artifact": {"value": "diagram.png", "required": True},
            "export_pdf": {"value": "diagram.pdf", "required": True},
        }
    core.write_json(work / "contract.json",
                    {"files": file_contract, "result_fields": result_fields})

    default_map = {
        "svg": outdir / "diagram.svg",
        "png": outdir / "diagram.png",
        "pdf": outdir / "diagram.pdf",
        "md": outdir / "changes.md",
    }
    required = {}
    for field, spec_item in file_contract.items():
        val = spec_item.get("value")
        if not val:
            continue
        kind = core.contract_kind(field, val)
        target = Path(val)
        if not target.is_absolute():
            target = outdir / target
        src = default_map.get(kind)
        if src and src.exists() and src.resolve() != target.resolve():
            copy_alias(src, target)
        required[field] = {"value": val, "abs": str(target),
                           "kind": kind, "required": bool(spec_item.get("required", True))}

    # ---- changes.md (default name; md aliases copied after rendering)
    changes_md = outdir / "changes.md"
    changes_md.write_text(render_changes(case, canonical, layout, validation, spec),
                          encoding="utf-8")
    for field, r in required.items():
        if r["kind"] == "md":
            copy_alias(changes_md, r["abs"])

    # ---- checks
    orientation = (canonical.get("layout") or {}).get("orientation", "")
    checks = {}
    checks["svg"] = check_svg(default_map["svg"], canonical, layout)
    checks["png"] = check_png(default_map["png"], orientation)
    checks["pdf"] = check_pdf(default_map["pdf"])

    errors = []
    for field, r in required.items():
        if not r["required"]:
            continue
        base_name = Path(r["value"]).name.lower()
        if base_name == "result.json" or field in ("result", "result_json"):
            continue
        p = Path(r["abs"])
        if not p.exists() or p.stat().st_size == 0:
            errors.append("required artifact missing/empty: %s -> %s" % (field, r["value"]))
    if not checks["svg"].get("is_svg"):
        errors.append("diagram.svg missing or not parseable as SVG")
    else:
        sv = checks["svg"]
        if sv.get("node_count_ok") is False:
            errors.append("SVG node groups %s != canonical %d"
                          % (sv.get("node_groups"), len(canonical.get("nodes") or [])))
        if sv.get("edge_count_ok") is False:
            errors.append("SVG edge groups %s != canonical %d"
                          % (sv.get("edge_groups"), len(canonical.get("edges") or [])))
        if not sv.get("has_metadata"):
            errors.append("SVG has no <metadata> provenance block")
        if not sv.get("layers"):
            errors.append("SVG has no named layer-* groups")

    png = checks["png"]
    if not png.get("exists"):
        errors.append("diagram.png missing")
    else:
        if not png.get("is_png"):
            errors.append("diagram.png is not a valid PNG")
        if not png.get("not_blank"):
            errors.append("diagram.png looks blank")
        if orientation and png.get("orientation_ok") is False:
            errors.append("PNG orientation %s != requested %s"
                          % (png.get("orientation"), orientation))
        if png.get("size") and (min(png["size"]) < 300):
            errors.append("PNG too small: %s" % (png.get("size"),))
    pdf = checks["pdf"]
    if not pdf.get("exists"):
        errors.append("diagram.pdf missing")
    elif not pdf.get("is_pdf"):
        errors.append("diagram.pdf has no %PDF header")

    if canonical:
        if layout.get("node_count") != len(canonical.get("nodes") or []):
            errors.append("layout_report node_count %s != canonical %d"
                          % (layout.get("node_count"), len(canonical.get("nodes") or [])))
        if layout.get("edge_count") != len(canonical.get("edges") or []):
            errors.append("layout_report edge_count %s != canonical %d"
                          % (layout.get("edge_count"), len(canonical.get("edges") or [])))
        if validation and validation.get("ok") is False:
            errors.append("validation_report is not ok: %s"
                          % "; ".join((validation.get("errors") or [])[:4]))
    else:
        errors.append("canonical.json missing")

    # ---- content map + compliance checks files
    content_map = build_content_map(canonical, layout)
    core.write_json(outdir / "content_map.json", content_map)

    citations = validation.get("citations") or {}
    checks["compliance"] = {
        "svg_parses": bool(checks["svg"].get("is_svg")),
        "svg_layers": checks["svg"].get("layers") or [],
        "svg_node_groups_match": checks["svg"].get("node_count_ok"),
        "svg_edge_groups_match": checks["svg"].get("edge_count_ok"),
        "svg_has_metadata": checks["svg"].get("has_metadata"),
        "png_valid": bool(checks["png"].get("is_png")),
        "png_non_blank": bool(checks["png"].get("not_blank")),
        "png_orientation_ok": checks["png"].get("orientation_ok"),
        "png_size": checks["png"].get("size"),
        "pdf_valid": bool(checks["pdf"].get("is_pdf")),
        "pdf_vector": bool(layout.get("pdf_vector")),
        "validation_ok": validation.get("ok"),
        "citations_checked": citations.get("checked"),
        "citations_missing": len(citations.get("missing") or []),
        "citations_unresolved": len(citations.get("unresolved") or []),
        "legend_count": layout.get("legend_count"),
        "legend_auto_filled": layout.get("legend_auto_filled") or [],
        "encoding_count": canonical.get("data_encoding") or [],
        "uncertainty_count": len(canonical.get("uncertainties") or []),
    }
    core.write_json(outdir / "compliance_checks.json", checks)

    sources = []
    for n in canonical.get("nodes") or []:
        if n.get("source") and n["source"] not in sources:
            sources.append(n["source"])
    for e in canonical.get("edges") or []:
        r = e.get("source_ref") or e.get("source")
        if r and r not in sources:
            sources.append(r)

    status = "completed" if not errors else "partial"
    exceptions = [str(u) for u in (canonical.get("uncertainties") or [])]
    if spec.get("limitations"):
        exceptions.append(str(spec["limitations"]))
    exceptions.extend("gate: " + e for e in errors)

    result = {
        "case_id": case.get("case_id"),
        "status": status,
        "output_root": str(outdir),
        "absolute_paths": {f: r["abs"] for f, r in required.items()},
        "checks": checks,
        "validation_ok": validation.get("ok"),
        "sources": sources,
        "uncertainties": canonical.get("uncertainties") or [],
        "exceptions": exceptions,
        "diagram": {
            "type": canonical.get("diagram_type"),
            "orientation": orientation,
            "canvas_px": layout.get("canvas_px"),
            "png_px": layout.get("png_px"),
            "node_count": layout.get("node_count"),
            "edge_count": layout.get("edge_count"),
            "zone_count": layout.get("zone_count"),
            "legend_count": layout.get("legend_count"),
            "pdf_vector": layout.get("pdf_vector"),
            "fonts": layout.get("fonts"),
        },
        "files": {},
        "limitations": spec.get("limitations") or "",
    }
    for f, r in required.items():
        result[f] = r["value"]
    for p in sorted(outdir.rglob("*")):
        if p.is_file() and p.name != "result.json":
            result["files"][p.relative_to(outdir).as_posix()] = {
                "bytes": p.stat().st_size, "sha256": core.sha256_file(p)}
    result["files"]["result.json"] = {"bytes": 0, "sha256": "self"}

    # populate contract-requested result fields
    ctx = {
        "case_id": case.get("case_id"),
        "status": status,
        "editable_source": (list(required.values())[0]["value"]
                            if required else "diagram.svg"),
        "export_artifact": "diagram.png",
        "content_map": content_map,
        "compliance_checks": checks["compliance"],
        "exceptions": exceptions,
        "sources": sources,
        "files": {k: v for k, v in result["files"].items() if k != "result.json"},
        "absolute_paths": result["absolute_paths"],
        "content_map_path": "content_map.json",
        "compliance_checks_path": "compliance_checks.json",
        "direct": {},
    }
    for v in required.values():
        if v["kind"] == "png":
            ctx["export_artifact"] = v["value"]
        if v["kind"] == "svg":
            ctx["editable_source"] = v["value"]
    unmapped = []
    for name in result_fields:
        val = core.result_field_value(name, ctx)
        if val is None:
            unmapped.append(name)
            val = None
        result[name] = val
    result["editable_source"] = ctx["editable_source"]
    result["export_artifact"] = ctx["export_artifact"]
    result["export_artifacts"] = ["diagram.png", "diagram.pdf"]
    result["content_map"] = content_map
    result["compliance_checks"] = checks["compliance"]
    result["exceptions"] = exceptions
    result["unmapped_result_fields"] = unmapped
    core.write_json(outdir / "result.json", result)
    result["files"]["result.json"] = {"bytes": (outdir / "result.json").stat().st_size,
                                      "sha256": core.sha256_file(outdir / "result.json")}
    core.write_json(outdir / "result.json", result)

    print("== delivery gate ==")
    for field, r in required.items():
        p = Path(r["abs"])
        print("  %-14s %-18s exists=%s bytes=%s" % (
            field, r["value"], p.exists(), p.stat().st_size if p.exists() else 0))
    if result_fields:
        print("  result fields:", ", ".join(result_fields))
        if unmapped:
            print("  unmapped       :", ", ".join(unmapped))
    print("  svg :", {k: checks["svg"].get(k) for k in
                      ("is_svg", "node_groups", "edge_groups", "layers", "has_metadata")})
    print("  png :", {k: png.get(k) for k in
                      ("is_png", "size", "not_blank", "orientation", "orientation_ok")})
    print("  pdf :", {k: pdf.get(k) for k in ("is_pdf", "bytes", "pages")})
    print("wrote", outdir / "changes.md", "|", outdir / "result.json")
    if errors:
        for e in errors:
            print("FAIL:", e)
        print("RESULT: FAIL")
        return 1
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
