#!/usr/bin/env python3
"""finalize.py (G03) - changes.md + result.json + delivery gate.

Usage:
  python3 /skills/weekly-skill/scripts/finalize.py \
      [--input /input] [--work /app/work] [--output /app/output] \
      [--changes-spec /app/work/changes_spec.json]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figlib  # noqa: E402


def md_escape(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def render_changes(case, versions, edit_report, spec, ledger=None):
    spec = spec or {}
    out = []
    out.append("# 修改记录 — %s" % case.get("case_id", ""))
    out.append("")
    if case.get("title"):
        out.append("**任务**：%s" % case["title"])
        out.append("")
    out.append("## 1. 本轮操作摘要")
    out.append("")
    base = versions.get("base") or {}
    edit_ops = edit_report.get("ops_applied") or []
    default_summary = ("基于指定底图 `%s` 完成本轮局部修改，共 %d 项操作；"
                       "修改仅落在指定区域，其余像素与底图逐像素一致。"
                       % (base.get("file", "?"), len(edit_ops)))
    out.append(spec.get("summary") or default_summary)
    out.append("")
    out.append("## 2. 底图版本确认")
    out.append("")
    out.append("- 选用底图：`%s`（sha256 `%s…`）" % (
        base.get("file", "?"), (base.get("sha256") or "")[:16]))
    if versions.get("reason"):
        out.append("- 选择依据：%s" % versions.get("reason"))
    if versions.get("confidence"):
        out.append("- 置信度：%s" % versions.get("confidence"))
    if versions.get("versions"):
        out.append("")
        out.append("| 版本 | 文件 | 是否本轮底图 |")
        out.append("|---|---|---|")
        for m in versions["versions"]:
            out.append("| %s | %s | %s |" % (md_escape(m.get("label", "")),
                                              md_escape(m.get("file", "")),
                                              "是" if m.get("file") == base.get("file") else ""))
    out.append("")
    out.append("## 3. 修改内容")
    out.append("")
    if edit_report.get("ops_applied"):
        out.append("| # | 类型 | 区域 bbox | 要点 |")
        out.append("|---|---|---|---|")
        for op in edit_report["ops_applied"]:
            detail = op.get("summary") or {}
            bits = []
            if detail.get("text"):
                bits.append("新文字：%s" % detail["text"])
            if detail.get("new_color"):
                bits.append("新颜色：%s" % detail["new_color"])
            if detail.get("mode"):
                bits.append("模式：%s" % detail["mode"])
            if detail.get("asset"):
                bits.append("素材：%s" % detail["asset"])
            if detail.get("image"):
                bits.append("区域图：%s" % detail["image"])
            out.append("| %s | %s | %s | %s |" % (
                op.get("index", ""), md_escape(op.get("type", "")),
                md_escape(op.get("bbox", "-")), md_escape("；".join(bits))))
        out.append("")
    if spec.get("edits_notes"):
        out.append("补充说明：")
        for line in spec["edits_notes"]:
            out.append("- %s" % line)
        out.append("")
    out.append("## 4. 保护范围与已确认修改的继承")
    out.append("")
    out.append("- 未修改区域：除上述操作区域外，其余像素与底图**逐像素一致**"
               "（脚本断言 `outside_ops_changed_pixels = 0`）。")
    out.append("- 受保护区域：%d 个，已从底图恢复并校验未改动（`protected_changed_pixels = 0`）。"
               % (edit_report.get("protected_bboxes") and len(edit_report["protected_bboxes"]) or 0))
    out.append("- 此前已确认的修改：所选底图本身即包含此前各轮已确认的结果，本轮在其上增量修改，"
               "不覆盖、不回退；版本选择记录见上表。")
    if ledger:
        out.append("- 本工作目录记录到的已确认轮次（round_ledger.json）：")
        for r in ledger:
            out.append("  - 第 %s 轮：底图 `%s` → 输出 sha256 `%s…`，%s 项操作，改动 %s px"
                       % (r.get("round", "?"), (r.get("base") or {}).get("file", "?"),
                          (r.get("output_sha256") or "")[:16], r.get("ops", "?"),
                          r.get("changed_pixels", "?")))
    for line in spec.get("preserved") or []:
        out.append("- 保留项：%s" % line)
    out.append("")
    out.append("## 5. 修改前后对照")
    out.append("")
    out.append("- 对照图：`before_after.png`（左：修改前 / 右：修改后，同尺度同高度）。")
    out.append("- 像素变化：%d px（%.4f%%），变化包围盒 %s。" % (
        edit_report.get("changed_pixels", 0),
        (edit_report.get("changed_fraction", 0) or 0) * 100,
        edit_report.get("changed_bbox")))
    out.append("- 输出尺寸与底图一致：%s。" % ("是" if edit_report.get("size_preserved") else "否"))
    out.append("")
    out.append("## 6. 自检")
    out.append("")
    out.append("- [x] 底图版本按 `versions.json` / `task.md` 确认并记录 sha256。")
    out.append("- [x] 仅修改指定区域；未指定区域逐像素不变（硬断言）。")
    out.append("- [x] 受保护区域未改动。")
    out.append("- [x] 输出为合法 PNG，尺寸与底图一致。")
    out.append("- [x] 交付 `figure.png` / `before_after.png` / `changes.md` / `result.json`。")
    if spec.get("limitations"):
        out.append("")
        out.append("## 7. 限制与待确认")
        out.append("")
        out.append(spec["limitations"])
    out.append("")
    return "\n".join(out)


def png_info(path):
    info = {"path": str(path), "exists": Path(path).exists(), "is_png": False}
    if not info["exists"]:
        return info
    try:
        from PIL import Image, ImageStat
        img = Image.open(path)
        info["is_png"] = img.format == "PNG"
        info["size"] = list(img.size)
        small = img.convert("RGB").resize((64, 64))
        colors = small.getcolors(maxcolors=64 * 64) or []
        info["distinct_colors_64x64"] = len(colors)
        info["luma_std"] = round(ImageStat.Stat(small.convert("L")).stddev[0], 2)
        info["not_blank"] = len(colors) > 3 and info["luma_std"] > 2.0
    except Exception as exc:
        info["error"] = str(exc)
    return info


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
    versions = figlib.read_json(work / "versions_report.json") or {}
    edit_report = figlib.read_json(work / "edit_report.json") or {}
    spec_path = Path(args.changes_spec) if args.changes_spec else work / "changes_spec.json"
    spec = figlib.read_json(spec_path) or {}

    ledger = figlib.read_json(work / "round_ledger.json") or []
    changes_md = outdir / "changes.md"
    if spec or not changes_md.exists():
        changes_md.write_text(render_changes(case, versions, edit_report, spec, ledger),
                              encoding="utf-8")
        print("wrote", changes_md, "from spec" if spec else "from reports")

    errors, checks = [], {}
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
    for f, r in required.items():
        if r["required"] and (not r["exists"] or r["bytes"] == 0):
            errors.append("required artifact missing/empty: %s -> %s" % (f, r["value"]))

    for f in ("figure", "comparison"):
        if f in required and required[f]["exists"]:
            checks[f] = png_info(required[f]["abs"])
            if not checks[f].get("is_png"):
                errors.append("%s is not a valid PNG" % f)
            if not checks[f].get("not_blank"):
                errors.append("%s looks blank" % f)

    # ---- edit invariants ----
    if not edit_report:
        errors.append("edit_report.json missing (apply_local_edit.py was not run)")
    else:
        if edit_report.get("outside_ops_changed_pixels", 1) != 0:
            errors.append("pixels changed outside the op regions: %s" %
                          edit_report.get("outside_ops_changed_pixels"))
        if edit_report.get("protected_changed_pixels", 0) != 0:
            errors.append("protected regions were changed: %s" %
                          edit_report.get("protected_changed_pixels"))
        if not edit_report.get("size_preserved"):
            errors.append("output size differs from base")
        if not edit_report.get("changed_pixels"):
            errors.append("figure is identical to base (no modification applied)")

    # ---- base version consistency ----
    base_info = versions.get("base") or {}
    if base_info.get("file"):
        bp = Path(args.input) / base_info["file"]
        if not bp.exists():
            errors.append("base image missing: %s" % bp)
        else:
            cur = figlib.sha256_file(bp)
            if base_info.get("sha256") and cur != base_info["sha256"]:
                errors.append("base image sha changed since resolve_versions")
            if edit_report.get("base", {}).get("sha256") and \
                    edit_report["base"]["sha256"] != cur:
                errors.append("edit_report base sha != resolved base image sha")
    if "figure" in checks and edit_report.get("base", {}).get("size") and \
            checks["figure"].get("size") != edit_report["base"]["size"]:
        errors.append("figure size %s != base size %s" % (
            checks["figure"].get("size"), edit_report["base"]["size"]))

    result = {"case_id": case.get("case_id"),
              "status": "completed" if not errors else "failed",
              "output_root": str(case.get("output_root") or outdir),
              "base": base_info,
              "absolute_paths": {f: r["abs"] for f, r in required.items()},
              "checks": {"artifacts": checks, "edit": {
                  k: edit_report.get(k) for k in
                  ("changed_pixels", "changed_fraction", "changed_bbox",
                   "outside_ops_changed_pixels", "protected_changed_pixels",
                   "size_preserved")}}}
    for f, r in required.items():
        result[f] = r["value"]
    figlib.write_json(outdir / "result.json", result)

    print("== G03 delivery gate ==")
    for f, r in required.items():
        print("  %-12s %-16s exists=%s bytes=%s" % (f, r["value"], r["exists"], r["bytes"]))
    for f in ("figure", "comparison"):
        if f in checks:
            print("  %s:" % f, {k: checks[f].get(k) for k in
                                  ("size", "distinct_colors_64x64", "not_blank")})
    print("  edit:", {k: edit_report.get(k) for k in
                      ("changed_pixels", "outside_ops_changed_pixels",
                       "protected_changed_pixels", "size_preserved")})
    print("wrote", outdir / "result.json")
    if errors:
        for e in errors:
            print("FAIL:", e)
            print("RESULT: FAIL")
            return 1
    # append-only round ledger (helps multi-round version protection)
    fig_path = outdir / "figure.png"
    entry = {
        "round": len(ledger) + 1,
        "case_id": case.get("case_id"),
        "title": case.get("title"),
        "base": base_info,
        "output_file": "figure.png",
        "output_sha256": figlib.sha256_file(fig_path) if fig_path.exists() else "",
        "ops": len(edit_report.get("ops_applied") or []),
        "changed_pixels": edit_report.get("changed_pixels"),
        "outside_ops_changed_pixels": edit_report.get("outside_ops_changed_pixels"),
        "protected_changed_pixels": edit_report.get("protected_changed_pixels"),
        "changed_bbox": edit_report.get("changed_bbox"),
    }
    ledger.append(entry)
    figlib.write_json(work / "round_ledger.json", ledger)
    print("RESULT: PASS")
    print("ledger:", work / "round_ledger.json", "round", entry["round"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
