#!/usr/bin/env python3
"""只读检查 XRD 图稿包：文件清单 + data.json 真值摘要 + SVG 结构摘要。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", default="/input", help="figure package directory (default /input)")
    ap.add_argument("--out", help="write JSON report here")
    args = ap.parse_args(argv)
    pkg = Path(args.package)
    rep = {"package": str(pkg), "exists": pkg.exists(), "files": [], "roles": {}, "truth": None,
           "svg": None, "warnings": []}
    if not pkg.exists():
        rep["warnings"].append("package directory does not exist")
    else:
        for p in sorted(pkg.rglob("*")):
            if p.is_file():
                rep["files"].append(str(p.relative_to(pkg)))
        def find(rel):
            p = pkg / rel
            if p.exists():
                return p
            cands = list(pkg.rglob(Path(rel).name))
            return cands[0] if cands else None
        fig = find("figure.svg")
        data = find("data.json")
        tool = find("tools/svg2png.py")
        rep["roles"] = {"figure_svg": str(fig.relative_to(pkg)) if fig else None,
                        "data_json": str(data.relative_to(pkg)) if data else None,
                        "svg2png_tool": str(tool.relative_to(pkg)) if tool else None,
                        "figure_png": str(find("figure.png").relative_to(pkg)) if find("figure.png") else None}
        if data:
            try:
                import xrd_truth as xt
                truth, raw = xt.load_truth(str(data))
                rep["truth"] = {
                    "raw_keys": truth.get("raw_keys"),
                    "samples": [{"name": s.get("name"), "color": s.get("color"),
                                 "peaks": [{"pos": p.get("pos"), "hkl": p.get("hkl")} for p in s.get("peaks") or []],
                                 "card": s.get("card"), "curve_points": len(s.get("curve") or []),
                                 "panel": s.get("panel")} for s in truth.get("samples") or []],
                    "cards": [{"code": c.get("code"), "n_peaks": len(c.get("peaks") or [])} for c in truth.get("cards") or []],
                    "panels": [{"id": tp.get("id"), "title": tp.get("title"),
                                "samples": [s.get("name") for s in tp.get("samples") or []],
                                "xlim": tp.get("xlim"), "xticks": tp.get("xticks")} for tp in truth.get("panels") or []],
                }
            except Exception as exc:
                rep["warnings"].append(f"data.json parse error: {type(exc).__name__}: {exc}")
        if fig:
            try:
                import svg_utils as su
                doc = su.SvgDoc(str(fig))
                texts = []
                for el in doc.text_nodes():
                    info = doc.text_info(el)
                    if info and info["text"]:
                        texts.append(info["text"])
                rep["svg"] = {"width": doc.width, "height": doc.height,
                              "n_texts": len(texts), "sample_texts": texts[:80],
                              "n_shapes": len(doc.shape_nodes()),
                              "n_paths": sum(1 for el in doc.iter_elements() if doc.tag(el) == "path")}
            except Exception as exc:
                rep["warnings"].append(f"figure.svg parse error: {type(exc).__name__}: {exc}")
    text = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
