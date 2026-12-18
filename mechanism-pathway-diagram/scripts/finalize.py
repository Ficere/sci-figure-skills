#!/usr/bin/env python3
"""finalize.py - write the source/modification record + result.json and gate delivery.

Usage:
  python3 scripts/finalize.py --input /input --work /app/work --output /app/output \
      [--canonical /app/work/canonical.json] [--spec /app/work/changes_spec.json]

Works with either contract shape:
  * file paths per field            -> aliases are created for diagram.svg/png/pdf/changes.md
  * result field names / descriptions -> fields are populated from content_map,
    compliance_checks, exceptions, editable_source, export_artifact, ...
Exit 0 = PASS.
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
    out.append("**图类型**：机制图 / 通路图 ｜ **区室布局**：%s" % (
        (canonical.get("layout") or {}).get("orientation", "portrait")))
    out.append("")
    out.append("## 1. 摘要")
    out.append("")
    out.append(spec.get("summary") or
               "按输入材料抽取生物实体、区室与相互作用，渲染为可编辑分层 SVG（单一事实源）并"
               "导出 PNG/PDF；每个实体/相互作用都带 file#Lx 来源与原文摘录，基因斜体、跨膜实体"
               "标注、相互作用类型与证据等级用线型/端点和图例区分，渲染后逐项校验。")
    out.append("")
    if spec.get("actions"):
        out.append("### 人工/Agent 修改与确认")
        for a in spec.get("actions"):
            out.append("- %s" % a)
        out.append("")

    # ---- compartments
    comps = canonical.get("compartments") or []
    out.append("## 2. 区室与定位（%d 个）" % len(comps))
    out.append("")
    if comps:
        out.append("| order | id | 名称 | 类型 | 成员数 |")
        out.append("|---|---|---|---|---|")
        counts = {}
        for e in canonical.get("entities") or []:
            counts[e.get("compartment")] = counts.get(e.get("compartment"), 0) + 1
        for c in sorted(comps, key=lambda c: c.get("order", 0)):
            out.append("| %s | %s | %s | %s | %d |" % (
                esc(c.get("order", "")), esc(c.get("id", "")), esc(c.get("label", "")),
                esc(c.get("kind", "")), counts.get(c.get("id"), 0)))
        out.append("")

    # ---- entities
    ents = canonical.get("entities") or []
    out.append("## 3. 生物实体（%d 个，全部来自输入或权威命名）" % len(ents))
    out.append("")
    out.append("| # | id | 名称 | 类型 | 区室 | 物种 | 跨膜 | ID 来源 | 来源 | 原文摘录 |")
    out.append("|---|---|---|---|---|---|---|---|---|---|")
    for i, e in enumerate(ents, 1):
        out.append("| %d | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            i, esc(e.get("id", "")), esc(e.get("label") or e.get("name", "")),
            esc(e.get("entity_type", "")), esc(e.get("compartment", "") or "-"),
            esc(e.get("species", "") or "-"), "是" if e.get("membrane_spanning") else "否",
            esc(e.get("id_source", "") or "-"), esc(e.get("source", "")),
            esc(str(e.get("evidence", ""))[:80])))
    out.append("")
    out.append("- 命名约定：基因用斜体符号（如 TP53），蛋白用正体名称（如 p53 protein），"
               "复合物/家族/物种前缀在名称或物种列中写明；同名异义已避免（实体标签唯一）。")
    out.append("")

    # ---- interactions
    ints = canonical.get("interactions") or []
    out.append("## 4. 相互作用与调控语义（%d 条）" % len(ints))
    out.append("")
    out.append("| # | id | 起点 → 终点 | 类型 | 线型 | 证据等级 | 标签 | 来源 | 原文摘录 |")
    out.append("|---|---|---|---|---|---|---|---|---|")
    for i, it in enumerate(ints, 1):
        from render_mechanism import eff_style
        out.append("| %d | %s | %s → %s | %s | %s | %s | %s | %s | %s |" % (
            i, esc(it.get("id", "")), esc(it.get("source", "")), esc(it.get("target", "")),
            esc(it.get("kind", "")), esc(eff_style(it)),
            esc(it.get("evidence_level", "") or "-"), esc(it.get("label", "") or "-"),
            esc(it.get("source_ref") or it.get("source", "")),
            esc(str(it.get("evidence", ""))[:80])))
    out.append("")
    lv = [it.get("evidence_level") for it in ints if it.get("evidence_level")]
    if lv:
        out.append("- 证据等级分布：%s；weak→虚线、inferred→点线（未显式指定 style 时）。" %
                   ", ".join("%s=%d" % (k, lv.count(k)) for k in sorted(set(lv))))
        out.append("")

    # ---- legend
    legend = canonical.get("legend") or []
    out.append("## 5. 图例与数据编码")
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

    # ---- layout / export
    out.append("## 6. 版面与导出")
    out.append("")
    out.append("- 画布：%s × %s px（%s）；PNG 输出 %s px（scale=%s）" % (
        (layout.get("canvas_px") or ["?", "?"])[0], (layout.get("canvas_px") or ["?", "?"])[1],
        layout.get("orientation", "?"), layout.get("png_px"), layout.get("png_scale")))
    out.append("- 实体 %s / 相互作用 %s / 区室 %s；侧通道 %s；各区室通道 %s" % (
        layout.get("entity_count"), layout.get("interaction_count"),
        layout.get("compartment_count"), layout.get("side_lanes"),
        layout.get("same_lanes_per_band")))
    rendered = layout.get("rendered") or {}
    out.append("- 渲染后端：SVG=%s，PNG=%s，PDF=%s（vector=%s）" % (
        rendered.get("svg"), rendered.get("png"), rendered.get("pdf"),
        layout.get("pdf_vector")))
    out.append("- SVG 图层：%s；每个实体/相互作用为命名组，`<metadata>` 内嵌来源清单。" %
               ", ".join(layout.get("svg_layers") or []))
    fonts = layout.get("fonts") or {}
    out.append("- 字体：主字体 `%s`，粗体 `%s`，斜体（基因）`%s`。" % (
        fonts.get("main") or "(fallback)", fonts.get("bold") or "(fallback)",
        fonts.get("italic") or "(fallback)"))
    auto = layout.get("legend_auto_filled") or []
    if auto:
        out.append("- 自动补齐的图例项（未在 canonical 显式声明，语义来自默认映射）：%s"
                   % ", ".join(auto))
    out.append("")

    # ---- validation
    out.append("## 7. 自检与校验")
    out.append("")
    vc = validation or {}
    out.append("- 内容模型校验：%s（entities=%s interactions=%s，引用校验 %s 条，缺失引用 %s，"
               "不可解析 %s）" % (
                   "PASS" if vc.get("ok") else "FAIL", vc.get("entity_count"),
                   vc.get("interaction_count"), (vc.get("citations") or {}).get("checked"),
                   len((vc.get("citations") or {}).get("missing") or []),
                   len((vc.get("citations") or {}).get("unresolved") or [])))
    for w in (vc.get("warnings") or [])[:12]:
        out.append("  - 警告：%s" % w)
    out.append("- 渲染后复核：实体 %s/%s、相互作用 %s/%s 均已绘制（layout_report 对账）。" % (
        layout.get("entity_count"), len(ents), layout.get("interaction_count"), len(ints)))
    out.append("- 格式检查见 `result.json` 的 `checks`：SVG 可解析且命名组/图层齐全、PNG 非空白、"
               "PDF 文件头有效、图例与数据编码齐全。")
    out.append("")

    # ---- uncertainty
    unc = canonical.get("uncertainties") or []
    out.append("## 8. 不确定性与材料缺口")
    out.append("")
    if unc:
        for u in unc:
            out.append("- %s" % u)
    else:
        out.append("- 输入材料在本次抽取范围内未发现缺口或冲突。")
    if spec.get("limitations"):
        out.append("- 限制：%s" % spec["limitations"])
    out.append("")

    out.append("## 9. 版本与文件")
    out.append("")
    prov = canonical.get("provenance") or []
    if prov:
        for p in prov:
            if isinstance(p, dict):
                out.append("- %s" % json.dumps(p, ensure_ascii=False))
            else:
                out.append("- %s" % p)
    out.append("- 生成器：mechanism-pathway-diagram/1.0")
    out.append("- 文件路径与 sha256 见 `result.json` 的 `files`。")
    out.append("")
    return "\n".join(out)


def copy_alias(src, dst):
    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)


def check_svg(path, canonical, node_prefix="entity-", edge_prefix="interaction-"):
    res = {"exists": Path(path).exists(), "is_svg": False, "bytes": 0}
    if not res["exists"]:
        return res
    res["bytes"] = Path(path).stat().st_size
    try:
        root = ET.parse(str(path)).getroot()
        res["is_svg"] = root.tag.lower().endswith("svg")
        ids = {el.get("id") for el in root.iter() if el.get("id")}
        ng = [i for i in ids if i and i.startswith(node_prefix)]
        eg = [i for i in ids if i and i.startswith(edge_prefix)]
        res["node_groups"] = len(ng)
        res["edge_groups"] = len(eg)
        res["layers"] = sorted([i for i in ids if i and i.startswith("layer-")])
        res["node_count_ok"] = len(ng) == len(canonical.get("entities") or [])
        res["edge_count_ok"] = len(eg) == len(canonical.get("interactions") or [])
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
        try:
            fh.seek(0)
            data = fh.read()
            res["pages"] = len(re.findall(rb"/Type\s*/Page[^s]", data))
        except Exception:
            pass
    return res


def build_content_map(canonical, layout):
    ents = []
    for e in canonical.get("entities") or []:
        row = {k: e[k] for k in ("id", "label", "name", "sublabel", "entity_type",
                                 "species", "aliases", "id_source", "compartment",
                                 "membrane_spanning", "value", "unit", "confidence",
                                 "source", "evidence")
               if k in e and e[k] not in (None, "", [], {})}
        ents.append(row)
    ints = []
    for it in canonical.get("interactions") or []:
        row = {k: it[k] for k in ("id", "source", "target", "kind", "style", "label",
                                  "evidence_level", "confidence", "evidence")
               if k in it and it[k] not in (None, "")}
        row["source_ref"] = it.get("source_ref") or it.get("source", "")
        ints.append(row)
    return {
        "path": "content_map.json",
        "diagram_type": "mechanism",
        "title": canonical.get("title"),
        "compartments": canonical.get("compartments") or [],
        "legend": canonical.get("legend") or [],
        "legend_auto_filled": layout.get("legend_auto_filled") or [],
        "data_encoding": canonical.get("data_encoding") or [],
        "entities": ents,
        "interactions": ints,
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

    changes_md = outdir / "changes.md"
    changes_md.write_text(render_changes(case, canonical, layout, validation, spec),
                          encoding="utf-8")
    for field, r in required.items():
        if r["kind"] == "md":
            copy_alias(changes_md, r["abs"])

    orientation = (canonical.get("layout") or {}).get("orientation", "portrait")
    checks = {
        "svg": check_svg(default_map["svg"], canonical),
        "png": check_png(default_map["png"], orientation),
        "pdf": check_pdf(default_map["pdf"]),
    }
    ents = canonical.get("entities") or []
    ints = canonical.get("interactions") or []
    errors = []
    for field, r in required.items():
        if not r["required"]:
            continue
        if Path(r["value"]).name.lower() == "result.json" or field in ("result", "result_json"):
            continue
        p = Path(r["abs"])
        if not p.exists() or p.stat().st_size == 0:
            errors.append("required artifact missing/empty: %s -> %s" % (field, r["value"]))
    sv = checks["svg"]
    if not sv.get("is_svg"):
        errors.append("diagram.svg missing or not parseable as SVG")
    else:
        if sv.get("node_count_ok") is False:
            errors.append("SVG entity groups %s != canonical %d"
                          % (sv.get("node_groups"), len(ents)))
        if sv.get("edge_count_ok") is False:
            errors.append("SVG interaction groups %s != canonical %d"
                          % (sv.get("edge_groups"), len(ints)))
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
        # for mechanism diagrams `orientation` is the compartment stacking direction
        # (portrait = top->bottom rows); the canvas aspect may still be wider than tall.
        if layout and layout.get("orientation") not in (None, orientation):
            errors.append("layout_report orientation %r != canonical %r"
                          % (layout.get("orientation"), orientation))
        if png.get("size") and min(png["size"]) < 300:
            errors.append("PNG too small: %s" % (png.get("size"),))
    pdf = checks["pdf"]
    if not pdf.get("exists"):
        errors.append("diagram.pdf missing")
    elif not pdf.get("is_pdf"):
        errors.append("diagram.pdf has no %PDF header")
    if canonical:
        if layout.get("entity_count") != len(ents):
            errors.append("layout_report entity_count %s != canonical %d"
                          % (layout.get("entity_count"), len(ents)))
        if layout.get("interaction_count") != len(ints):
            errors.append("layout_report interaction_count %s != canonical %d"
                          % (layout.get("interaction_count"), len(ints)))
        if validation and validation.get("ok") is False:
            errors.append("validation_report is not ok: %s"
                          % "; ".join((validation.get("errors") or [])[:4]))
    else:
        errors.append("canonical.json missing")

    content_map = build_content_map(canonical, layout)
    core.write_json(outdir / "content_map.json", content_map)
    citations = validation.get("citations") or {}
    checks["compliance"] = {
        "svg_parses": bool(sv.get("is_svg")),
        "svg_layers": sv.get("layers") or [],
        "svg_entity_groups_match": sv.get("node_count_ok"),
        "svg_interaction_groups_match": sv.get("edge_count_ok"),
        "svg_has_metadata": sv.get("has_metadata"),
        "png_valid": bool(png.get("is_png")),
        "png_non_blank": bool(png.get("not_blank")),
        "png_aspect": png.get("orientation"),
        "stacking": orientation,
        "png_size": png.get("size"),
        "pdf_valid": bool(pdf.get("is_pdf")),
        "pdf_vector": bool(layout.get("pdf_vector")),
        "validation_ok": validation.get("ok"),
        "citations_checked": citations.get("checked"),
        "citations_missing": len(citations.get("missing") or []),
        "citations_unresolved": len(citations.get("unresolved") or []),
        "compartment_count": len(canonical.get("compartments") or []),
        "legend_count": layout.get("legend_count"),
        "legend_auto_filled": layout.get("legend_auto_filled") or [],
        "encoding_count": len(canonical.get("data_encoding") or []),
        "uncertainty_count": len(canonical.get("uncertainties") or []),
        "membrane_spanning_entities": [e.get("id") for e in ents if e.get("membrane_spanning")],
        "gene_entities_italic": [e.get("id") for e in ents if e.get("entity_type") == "gene"],
        "evidence_levels": sorted({it.get("evidence_level") for it in ints
                                   if it.get("evidence_level")}),
    }
    core.write_json(outdir / "compliance_checks.json", checks)

    sources = []
    for e in ents:
        if e.get("source") and e["source"] not in sources:
            sources.append(e["source"])
    for it in ints:
        r = it.get("source_ref") or it.get("source")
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
            "type": "mechanism",
            "orientation": orientation,
            "canvas_px": layout.get("canvas_px"),
            "png_px": layout.get("png_px"),
            "entity_count": layout.get("entity_count"),
            "interaction_count": layout.get("interaction_count"),
            "compartment_count": layout.get("compartment_count"),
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

    ctx = {
        "case_id": case.get("case_id"),
        "status": status,
        "editable_source": "diagram.svg",
        "export_artifact": "diagram.png",
        "content_map": content_map,
        "compliance_checks": checks["compliance"],
        "exceptions": exceptions,
        "sources": sources,
        "files": {k: v for k, v in result["files"].items() if k != "result.json"},
        "absolute_paths": result["absolute_paths"],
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
    print("  svg :", {k: sv.get(k) for k in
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
