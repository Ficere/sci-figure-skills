#!/usr/bin/env python3
"""本地自检（S01）：自造双面板 XRD 图稿包（非隐藏/正式案例），
注入四类错误（样品名、图例颜色、峰位/晶面指数标签、PDF 卡片号）并验证：
  * 全部注入错误被发现并修对
  * 正确元素不被误改/误报（干净模板 0 issue）
  * 曲线路径数据一字未改
  * figure.png 由修复后的 figure.svg 经 tools/svg2png.py 重新导出
运行： python3 scripts/selfcheck.py --work work --out work/selfcheck_report.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent

SAMPLES = {
    "Sample A": {"color": "#1f77b4", "card": "PDF#78-1234",
                 "peaks": [(25.3, "101", 100), (37.8, "004", 70), (48.0, "200", 55)]},
    "Sample B": {"color": "#d62728", "card": "PDF#80-2222",
                 "peaks": [(27.4, "110", 100), (36.1, "101", 65), (54.3, "200", 50)]},
    "Sample C": {"color": "#2ca02c", "card": "PDF#71-5555",
                 "peaks": [(26.6, "002", 100), (33.9, "101", 75), (50.2, "004", 60)]},
}
PANELS = [
    {"id": "a", "title": "(a) XRD patterns", "samples": ["Sample A", "Sample B"],
     "geom": (70, 80, 420, 380), "xlim": (10.0, 80.0), "xticks": list(range(10, 90, 10))},
    {"id": "b", "title": "(b) Comparative XRD", "samples": ["Sample B", "Sample C"],
     "geom": (770, 80, 420, 380), "xlim": (10.0, 80.0), "xticks": list(range(10, 90, 10))},
]
W, H = 1400, 720


def gauss(x, mu, sigma):
    return math.exp(-((x - mu) ** 2) / (2 * sigma ** 2))


def curve_xy(sample, xlim=(10.0, 80.0), n=241, baseline=400.0, height=50.0):
    xs = [xlim[0] + (xlim[1] - xlim[0]) * i / (n - 1) for i in range(n)]
    ys = []
    for x in xs:
        v = 0.0
        for pos, hkl, inten in sample["peaks"]:
            v += (inten / 100.0) * gauss(x, pos, 0.22)
        ys.append(baseline - height * v)
    return xs, ys


def build_data():
    samples = []
    for name, s in SAMPLES.items():
        xs, ys = curve_xy(s)
        samples.append({
            "name": name, "color": s["color"], "pdf": s["card"],
            "peaks": [{"two_theta": p, "hkl": h, "intensity": i} for p, h, i in s["peaks"]],
            "curve": {"x": [round(x, 3) for x in xs], "y": [round(y, 2) for y in ys]},
        })
    cards = []
    for name, s in SAMPLES.items():
        cards.append({"pdf": s["card"],
                      "peaks": [{"two_theta": p, "hkl": h, "intensity": i} for p, h, i in s["peaks"]]})
    return {
        "case_id": "SYN-S01-XRD",
        "figure": {"layout": "double", "width": W, "height": H},
        "samples": samples,
        "cards": cards,
        "panels": [{"id": p["id"], "title": p["title"], "samples": p["samples"],
                    "xlim": list(p["xlim"]), "xticks": p["xticks"]} for p in PANELS],
    }


def build_svg(faults=None):
    faults = faults or {}
    legend_faults = faults.get("legend", {})
    peak_faults = faults.get("peaks", {})
    card_faults = faults.get("cards", {})
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
             f'<rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>']
    sdefs = [("Sample A", ["Sample A", "Sample B"]), ("Sample B", ["Sample B", "Sample C"])]
    for pi, p in enumerate(PANELS):
        x0, y0, w, h = p["geom"]
        xmin, xmax = p["xlim"]
        def sx(v):
            return x0 + (v - xmin) / (xmax - xmin) * w
        parts.append(f'<g id="panel-{p["id"]}">')
        parts.append(f'<text x="{x0 + w / 2:.1f}" y="{y0 - 28}" font-family="Arial" font-size="17" '
                     f'text-anchor="middle" fill="#111111" font-weight="bold">{p["title"]}</text>')
        parts.append(f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" fill="none" stroke="#333333" stroke-width="1.5"/>')
        for v in p["xticks"]:
            parts.append(f'<text x="{sx(v):.1f}" y="{y0 + h + 22}" font-family="Arial" font-size="13" '
                         f'text-anchor="middle" fill="#111111">{v}</text>')
        parts.append(f'<text x="{x0 + w / 2:.1f}" y="{y0 + h + 46}" font-family="Arial" font-size="14" '
                     f'text-anchor="middle" fill="#111111">2θ (°)</text>')
        for val in (0, 20, 40, 60, 80):
            yy = y0 + h - val / 80.0 * h
            parts.append(f'<text x="{x0 - 10}" y="{yy + 4.5:.1f}" font-family="Arial" font-size="12" '
                         f'text-anchor="end" fill="#111111">{val}</text>')
        # 曲线与标注
        for si, sname in enumerate(p["samples"]):
            s = SAMPLES[sname]
            baseline = y0 + h - 50 - si * 140
            xs, ys = curve_xy(s, p["xlim"], baseline=baseline)
            d = "M " + " L ".join(f"{sx(x):.2f} {y:.2f}" for x, y in zip(xs, ys))
            slug = re.sub(r"[^a-z0-9]+", "-", sname.lower())
            parts.append(f'<path id="curve-{p["id"]}-{slug}" d="{d}" fill="none" stroke="{s["color"]}" '
                         f'stroke-width="2" data-sample="{sname}"/>')
            # 峰位标签（含 hkl）
            for ki, (pos, hkl, inten) in enumerate(s["peaks"]):
                px = sx(pos)
                idx = min(range(len(xs)), key=lambda j: abs(xs[j] - pos))
                py = ys[idx] - 10
                label = f"{pos:.1f}° ({hkl})"
                label = peak_faults.get((p["id"], sname, ki), label)
                parts.append(f'<text x="{px:.1f}" y="{py:.1f}" font-family="Arial" font-size="12" '
                             f'text-anchor="middle" fill="#111111" class="peak-label">{label}</text>')
            # 卡片号（该样品基线下方）
            card_label = s["card"]
            card_label = card_faults.get((p["id"], sname), card_label)
            parts.append(f'<text x="{x0 + 8}" y="{baseline + 18:.1f}" font-family="Arial" font-size="13" '
                         f'text-anchor="start" fill="#222222" class="card-label">{card_label}</text>')
        # 图例（swatch + 名称）
        correct = [{"name": sname, "swatch": SAMPLES[sname]["color"]} for sname in p["samples"]]
        entries = legend_faults.get(p["id"], correct)
        parts.append(f'<g id="legend-{p["id"]}">')
        for li, e in enumerate(entries):
            yy = y0 + 18 + li * 28
            parts.append(f'<rect x="{x0 + 18}" y="{yy}" width="26" height="10" fill="{e["swatch"]}"/>')
            parts.append(f'<text x="{x0 + 52}" y="{yy + 9.5}" font-family="Arial" font-size="13" '
                         f'text-anchor="start" fill="#111111" class="legend-text">{e["name"]}</text>')
        parts.append('</g>')
        parts.append('</g>')
    parts.append('</svg>')
    return "\n".join(parts)


def write_pkg(pkg: Path, faults=None, data=None):
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "figure.svg").write_text(build_svg(faults), encoding="utf-8")
    (pkg / "figure.png").write_bytes(b"ORIGINAL-PLACEHOLDER-PNG\n")
    (pkg / "data.json").write_text(json.dumps(data or build_data(), ensure_ascii=False, indent=2), encoding="utf-8")
    (pkg / "tools").mkdir(exist_ok=True)
    (pkg / "tools" / "svg2png.py").write_text(
        "#!/usr/bin/env python3\n"
        "import os, sys\n"
        "sys.path.insert(0, os.environ.get('XRD_SKILL_SCRIPTS', ''))\n"
        "from render_preview import render_svg_to_png\n"
        "inp, out = sys.argv[1], sys.argv[2]\n"
        "res = render_svg_to_png(inp, out)\n"
        "print(res or 'failed')\n"
        "sys.exit(0 if res else 1)\n", encoding="utf-8")


def svg_curves(path):
    root = ET.parse(str(path)).getroot()
    out = []
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "path" and el.get("d"):
            out.append((el.get("id"), el.get("d"), el.get("stroke"), el.get("fill")))
    return out


def run_fix(pkg, out, env=None):
    e = dict(os.environ)
    e["PYTHONDONTWRITEBYTECODE"] = "1"
    e["XRD_SKILL_SCRIPTS"] = str(HERE)
    if env:
        e.update(env)
    proc = subprocess.run([sys.executable, str(HERE / "fix_figure.py"), str(pkg), str(out)],
                          capture_output=True, text=True, env=e, timeout=240)
    info = {"rc": proc.returncode, "stderr_tail": proc.stderr[-500:], "stdout_tail": proc.stdout[-300:]}
    rp = out / "result.json"
    ip = out / "issues.json"
    info["result_exists"] = rp.exists()
    info["issues_exists"] = ip.exists()
    if rp.exists():
        info["result"] = json.loads(rp.read_text(encoding="utf-8"))
    if ip.exists():
        info["issues_doc"] = json.loads(ip.read_text(encoding="utf-8"))
    return info


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="work")
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    work = Path(args.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    report = {"work": str(work), "cases": [], "checks": [], "all_ok": False}

    def check(name, cond, detail=""):
        report["checks"].append({"check": name, "ok": bool(cond), "detail": str(detail)[:400]})

    # ---------- case 1: 注入错误 ----------
    faults1 = {
        "legend": {
            "a": [{"name": "Sample B", "swatch": "#1f77b4"},   # 名称错（swatch 是 A 的蓝）
                  {"name": "Sample B", "swatch": "#2ca02c"}],   # 图例颜色错（应为 B 的红）
            "b": [{"name": "Sample B", "swatch": "#2ca02c"},   # swatch 是 C 的绿
                  {"name": "Sample C", "swatch": "#d62728"}],   # swatch 是 B 的红
        },
        "peaks": {
            ("a", "Sample A", 0): "30.0° (101)",   # 峰位数值错
            ("a", "Sample B", 1): "36.1° (111)",   # hkl 错
            ("b", "Sample C", 1): "35.0° (002)",   # 峰位数值错
        },
        "cards": {
            ("a", "Sample A"): "PDF#00-0000",      # 卡片号错（非有效 code）
            ("a", "Sample B"): "PDF#78-1234",      # 卡片号与 A 互换（仍是有效 code）
            ("b", "Sample C"): "PDF#99-8888",      # 卡片号错
        },
    }
    pkg1 = work / "pkg1"
    if pkg1.exists():
        shutil.rmtree(pkg1)
    write_pkg(pkg1, faults1)
    out1 = work / "out1"
    if out1.exists():
        shutil.rmtree(out1)
    r1 = run_fix(pkg1, out1)
    report["cases"].append({"name": "faulty_package", "rc": r1["rc"], "result": r1.get("result", {}).get("status"),
                            "fixed": r1.get("result", {}).get("fixed_count"),
                            "by_type": r1.get("result", {}).get("by_type")})
    if r1.get("result", {}).get("status") == "completed":
        res = r1["result"]
        iss = r1["issues_doc"]
        check("1.status", res["status"] == "completed")
        check("1.issue_total", res["issue_count"] == 11, res["issue_count"])
        bt = res.get("by_type", {})
        check("1.by_type", bt.get("sample_name") == 1 and bt.get("legend_color") == 3 and
              bt.get("card_number") == 3 and bt.get("peak_label") == 2 and bt.get("hkl_label") == 2,
              bt)
        check("1.curves_unchanged", res.get("curves_unchanged") is True)
        check("1.png_reexported", res.get("png_reexported") is True, res.get("png_backend"))
        out_svg = out1 / "figure.svg"
        txt = out_svg.read_text(encoding="utf-8")
        root = ET.parse(out_svg).getroot()
        texts = ["".join(el.itertext()).strip() for el in root.iter() if el.tag.split("}")[-1] == "text"]
        check("1.peak_fixed_A", "25.3° (101)" in texts and "30.0° (101)" not in texts)
        check("1.hkl_fixed_B", "36.1° (101)" in texts and "36.1° (111)" not in texts)
        check("1.peak_fixed_C", "33.9° (101)" in texts and "35.0° (002)" not in texts)
        check("1.card_A_fixed", "PDF#78-1234" in texts and "PDF#00-0000" not in texts)
        check("1.card_B_fixed", "PDF#80-2222" in texts)
        check("1.card_C_fixed", "PDF#71-5555" in texts and "PDF#99-8888" not in texts)
        # 曲线几何对比
        orig_curves = {c[0]: c[1] for c in svg_curves(pkg1 / "figure.svg")}
        new_curves = {c[0]: c[1] for c in svg_curves(out_svg)}
        check("1.curve_paths_identical", orig_curves == new_curves and len(new_curves) == 4,
              f"orig={len(orig_curves)} new={len(new_curves)}")
        # 图例文本与 swatch 颜色
        root_new = ET.parse(out_svg).getroot()
        legends = {}
        for g in root_new.iter():
            if g.tag.split("}")[-1] == "g" and (g.get("id") or "").startswith("legend-"):
                rects = [el for el in g if el.tag.split("}")[-1] == "rect"]
                txts = [el for el in g if el.tag.split("}")[-1] == "text"]
                legends[g.get("id")] = [("".join(txts[i].itertext()), rects[i].get("fill")) for i in range(min(len(rects), len(txts)))]
        la = legends.get("legend-a", [])
        lb = legends.get("legend-b", [])
        check("1.legend_a_fixed", la == [("Sample A", "#1f77b4"), ("Sample B", "#d62728")], la)
        check("1.legend_b_fixed", lb == [("Sample B", "#d62728"), ("Sample C", "#2ca02c")], lb)
        # issues.json 结构
        check("1.issues_json", len(iss.get("issues", [])) == 11 and
              all(i.get("fixed") and i.get("before") is not None and i.get("after") is not None
                  and i.get("evidence") for i in iss["issues"]))
        check("1.issues_fields", all(k in iss["issues"][0] for k in ("type", "element", "before", "after", "expected", "evidence", "fixed", "status")))
        # PNG
        png = out1 / "figure.png"
        check("1.png_file", png.exists() and png.stat().st_size > 100 and not png.read_bytes().startswith(b"ORIGINAL"),
              png.stat().st_size if png.exists() else None)
        check("1.outputs", set(res.get("outputs", [])) >= {"figure.svg", "figure.png", "issues.json", "result.json"})
        check("1.audit", res.get("checked", {}).get("peak_labels_checked", 0) >= 9)
    else:
        check("1.completed", False, r1.get("result", {}).get("error") or r1.get("stderr_tail"))

    # ---------- case 2: 干净模板（不应误报/误改） ----------
    pkg2 = work / "pkg2"
    if pkg2.exists():
        shutil.rmtree(pkg2)
    write_pkg(pkg2, {})
    out2 = work / "out2"
    if out2.exists():
        shutil.rmtree(out2)
    r2 = run_fix(pkg2, out2)
    report["cases"].append({"name": "clean_package", "rc": r2["rc"], "result": r2.get("result", {}).get("status"),
                            "issues": r2.get("result", {}).get("issue_count")})
    if r2.get("result", {}).get("status") == "completed":
        check("2.zero_issues", r2["result"].get("issue_count") == 0, r2["result"].get("issue_count"))
        check("2.zero_unresolved", r2["result"].get("unresolved_count") == 0, r2["result"].get("unresolved_count"))
        def _texts_and_curves(path):
            root_ = ET.parse(path).getroot()
            ts = ["".join(el.itertext()) for el in root_.iter() if el.tag.split("}")[-1] == "text"]
            cs = [el.get("d") for el in root_.iter() if el.tag.split("}")[-1] == "path"]
            return ts, cs
        check("2.unchanged_text", _texts_and_curves(out2 / "figure.svg") == _texts_and_curves(pkg2 / "figure.svg"))
        check("2.audit_checked", r2["result"]["checked"].get("card_labels_checked", 0) == 4 and
              r2["result"]["checked"].get("peak_labels_checked", 0) == 12,
              r2["result"].get("checked"))
    else:
        check("2.completed", False, r2.get("result", {}).get("error") or r2.get("stderr_tail"))

    # ---------- case 3: 另一类错误组合（图例仅颜色错 + 卡片互换 + 峰位数值错） ----------
    faults3 = {
        "legend": {"a": [{"name": "Sample A", "swatch": "#d62728"}, {"name": "Sample B", "swatch": "#d62728"}]},
        "peaks": {("b", "Sample B", 0): "20.0° (110)"},
        "cards": {("b", "Sample B"): "PDF#71-5555", ("b", "Sample C"): "PDF#80-2222"},
    }
    pkg3 = work / "pkg3"
    if pkg3.exists():
        shutil.rmtree(pkg3)
    write_pkg(pkg3, faults3)
    out3 = work / "out3"
    if out3.exists():
        shutil.rmtree(out3)
    r3 = run_fix(pkg3, out3)
    report["cases"].append({"name": "mixed_faults", "rc": r3["rc"], "result": r3.get("result", {}).get("status"),
                            "issues": r3.get("result", {}).get("issue_count"),
                            "by_type": r3.get("result", {}).get("by_type")})
    if r3.get("result", {}).get("status") == "completed":
        bt3 = r3["result"].get("by_type", {})
        check("3.by_type", bt3.get("legend_color") == 1 and bt3.get("peak_label") == 1 and
              bt3.get("card_number") == 2, bt3)
        root3 = ET.parse(out3 / "figure.svg").getroot()
        txts3 = ["".join(el.itertext()).strip() for el in root3.iter() if el.tag.split("}")[-1] == "text"]
        check("3.peak_fixed", "27.4° (110)" in txts3 and "20.0° (110)" not in txts3)
        check("3.card_fixed", "PDF#80-2222" in txts3 and "PDF#71-5555" in txts3)
        sw = []
        for g in root3.iter():
            if g.tag.split("}")[-1] == "g" and g.get("id") == "legend-a":
                sw = [el.get("fill") for el in g if el.tag.split("}")[-1] == "rect"]
        check("3.swatch_fixed", sw == ["#1f77b4", "#d62728"], sw)
    else:
        check("3.completed", False, r3.get("result", {}).get("error") or r3.get("stderr_tail"))

    # ---------- case 4: 失败路径（缺 data.json）仍写 result.json ----------
    pkg4 = work / "pkg4"
    if pkg4.exists():
        shutil.rmtree(pkg4)
    pkg4.mkdir(parents=True)
    (pkg4 / "figure.svg").write_text(build_svg({}), encoding="utf-8")
    out4 = work / "out4"
    if out4.exists():
        shutil.rmtree(out4)
    r4 = run_fix(pkg4, out4)
    check("4.failed_result", r4.get("result_exists") and r4.get("result", {}).get("status") == "failed",
          r4.get("result", {}).get("error"))
    report["cases"].append({"name": "missing_data_json", "result": r4.get("result", {}).get("status")})

    report["all_ok"] = all(c["ok"] for c in report["checks"])
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if report["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
