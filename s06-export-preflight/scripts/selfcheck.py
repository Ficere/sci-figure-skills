#!/usr/bin/env python3
"""本地自检：用合成案例（非隐藏/正式案例）跑通 TIFF/PDF/EPS 与异常路径。

运行：
    python3 scripts/selfcheck.py --work work
需要运行环境中存在 matplotlib（与正式运行时一致）。缺 Pillow 的 TIFF 降级通道
单独用 tiff_io 单元测试验证。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent


def write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def run_case(name, work: Path, req: dict, fig_script: Path, expect_pass=True, timeout=240):
    case_dir = work / name
    out = case_dir / "out"
    if case_dir.exists():
        shutil.rmtree(case_dir)
    out.mkdir(parents=True, exist_ok=True)
    req_path = case_dir / "requirements.json"
    write(req_path, json.dumps(req, ensure_ascii=False, indent=2))
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["MPLCONFIGDIR"] = str(work / ".mplconfig")
    cmd = [sys.executable, str(HERE / "export_artwork.py"), str(req_path), str(fig_script), str(out)]
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout)
    info = {"name": name, "cmd": " ".join(cmd), "returncode": proc.returncode,
            "stdout_tail": proc.stdout[-500:], "stderr_tail": proc.stderr[-800:],
            "result_exists": (out / "result.json").exists()}
    if not info["result_exists"]:
        info["ok"] = False
        info["why"] = "result.json missing"
        return info
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    pre = None
    if (out / "preflight.json").exists():
        pre = json.loads((out / "preflight.json").read_text(encoding="utf-8"))
    info.update({
        "status": result.get("status"),
        "error": result.get("error"),
        "all_pass": result.get("all_pass"),
        "failed_checks": result.get("failed_checks"),
        "preflight_exists": pre is not None,
        "checks": {k: {"required": v.get("required"), "measured": v.get("measured"),
                       "pass": v.get("pass")} for k, v in (pre or {}).get("checks", {}).items()},
        "figure_metrics": (pre or {}).get("figure_metrics"),
        "measured": {k: (pre or {}).get("measured", {}).get(k) for k in (
            "format", "width_px", "height_px", "dpi_x", "dpi_y", "mode", "compression",
            "physical_width_mm", "physical_height_mm", "color_mode", "font_embedded",
            "transparent", "readable", "raster_images", "file_size_bytes", "reader",
            "render_backend")},
        "environment": result.get("environment"),
    })
    ok = result.get("status") == "completed"
    if expect_pass is True:
        ok = ok and bool(result.get("all_pass"))
    elif expect_pass is False:
        ok = ok and (result.get("all_pass") is False)
    info["ok"] = ok
    info["expected_pass"] = expect_pass
    return info


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="work")
    ap.add_argument("--out", default=None, help="selfcheck report json")
    args = ap.parse_args(argv)
    work = Path(args.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    report = {"work": str(work), "python": sys.version, "cases": [], "unit": {}}

    # 检查依赖是否可用（没有 matplotlib 时自检只能报环境限制）
    try:
        import matplotlib  # noqa: F401
        import numpy  # noqa: F401
        have_mpl = True
    except Exception as exc:
        have_mpl = False
        report["environment_error"] = f"matplotlib/numpy unavailable: {exc}"
    if not have_mpl:
        text = json.dumps(report, ensure_ascii=False, indent=2)
        if args.out:
            Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(text)
        return 2

    example_fig = SKILL / "examples" / "example_figure.py"
    # 中文 + 混排公式的合成图（验证 CJK 回退与简单 LaTeX->Unicode 处理）
    cn_fig = work / "_cn_figure.py"
    write(cn_fig, '''def make_figure():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(5.5, 3.6))
    ax.plot([0, 1, 2, 3], [0, 1, 4, 9], color="#1f77b4", lw=1.3, label="\\u6837\\u54c1 A")
    ax.plot([0, 1, 2, 3], [0, 0.5, 3, 7], color="#d62728", lw=1.3, label="\\u6837\\u54c1 B")
    ax.set_xlabel("\\u5faa\\u73af\\u6b21\\u6570 (cycle)")
    ax.set_ylabel("\\u6bd4\\u5bb9\\u91cf (mAh g$^{-1}$)")
    ax.set_title("\\u7535\\u6c60\\u5faa\\u73af\\u6027\\u80fd\\uff08\\u5408\\u6210\\u81ea\\u68c0\\uff09")
    ax.legend()
    fig.tight_layout()
    return fig
''')

    cases = [
        ("s6_tiff_rgb_lzw", {
            "case_id": "SC-TIFF", "file_name": "s6_tiff.tiff", "format": "TIFF",
            "width_mm": 85, "height_mm": 60, "dpi": 300, "color_mode": "RGB",
            "compression": "LZW", "font": "DejaVu Sans", "embed_font": True,
            "transparent": False, "min_line_width_pt": 0.5, "max_file_size_kb": 4096},
         example_fig, True),
        ("s6_pdf_transparent", {
            "case_id": "SC-PDF", "file_name": "s6_pdf.pdf", "format": "PDF",
            "width_mm": 120, "height_mm": 80, "dpi": 600, "color_mode": "RGB",
            "font": "DejaVu Sans", "embed_font": True, "transparent": True,
            "min_line_width_pt": 0.5, "max_file_size_kb": 2048},
         example_fig, True),
        ("s6_eps_cmyk", {
            "case_id": "SC-EPS", "file_name": "s6_eps.eps", "format": "EPS",
            "width_mm": 90, "height_mm": 60, "dpi": 600, "color_mode": "CMYK",
            "font": "DejaVu Sans", "embed_font": True, "transparent": False,
            "min_line_width_pt": 0.5, "max_file_size_kb": 4096},
         example_fig, True),
        ("s6_tiff_gray_cn_nested", {
            "case_id": "SC-GRAY-CN",
            "requirements": {"file_name": "s6_cn.tif", "resolution": [600, 600],
                             "figure_size": [100, 70], "unit": "mm",
                             "color_space": "grayscale", "compression": "deflate",
                             "transparent": False, "line_width_pt": 0.8,
                             "font": "Arial", "max_file_size": "2 MB"}},
         cn_fig, True),
        ("s6_negative_size_limit", {
            "case_id": "SC-NEG", "file_name": "s6_small.tiff", "format": "TIFF",
            "width_mm": 85, "height_mm": 60, "dpi": 300, "color_mode": "RGB",
            "compression": "LZW", "max_file_size_bytes": 1000},
         example_fig, False),
    ]
    for name, req, fig, expect_pass in cases:
        try:
            info = run_case(name, work, req, fig, expect_pass)
        except Exception as exc:
            info = {"name": name, "ok": False, "error": f"selfcheck runner error: {exc}"}
        report["cases"].append(info)

    # ---- 单元测试：纯标准库 PNG 解码 / TIFF 写出 / preflight 降级 ----
    unit = {"tiff_io": {}, "failure_paths": {}}
    try:
        sys.path.insert(0, str(HERE))
        import tiff_io
        import preflight as pf
        import matplotlib
        matplotlib.use("Agg")
        spec = __import__("importlib.util").util.spec_from_file_location("ex_fig", str(example_fig))
        mod = __import__("importlib.util").util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        fig = mod.make_figure()
        png_path = work / "_unit.png"
        fig.savefig(png_path, dpi=150)
        w, h, ch, px = tiff_io.decode_png(png_path.read_bytes())
        rgb = tiff_io.to_rgb8(px, ch)
        tiff_path = work / "_unit_deflate.tiff"
        tiff_io.write_tiff(str(tiff_path), w, h, 3, rgb, compression="deflate", dpi=150)
        head = tiff_io.read_tiff_header(str(tiff_path))
        unit["tiff_io"] = {"png_size": [w, h, ch], "tiff_header": head,
                           "bytes": tiff_path.stat().st_size}
        # Pillow 若能读则交叉校验
        try:
            from PIL import Image
            im = Image.open(tiff_path)
            im.load()
            unit["tiff_io"]["pillow_cross_check"] = {"size": list(im.size), "mode": im.mode,
                                                      "compression": im.info.get("compression")}
        except Exception as exc:
            unit["tiff_io"]["pillow_cross_check"] = f"skipped: {exc}"
        # 隐藏 PIL 后 preflight 仍能读 TIFF
        saved = {k: sys.modules.get(k) for k in list(sys.modules) if k == "PIL" or k.startswith("PIL.")}
        for k in list(saved):
            sys.modules.pop(k, None)
        sys.modules["PIL"] = None
        try:
            m = pf._measure_tiff(str(tiff_path))
            unit["preflight_fallback"] = {k: m.get(k) for k in (
                "format", "width_px", "height_px", "mode", "compression", "dpi_x", "dpi_y",
                "readable", "reader")}
        finally:
            for k in list(sys.modules):
                if k == "PIL" or k.startswith("PIL."):
                    sys.modules.pop(k, None)
            for k, v in saved.items():
                if v is not None:
                    sys.modules[k] = v
    except Exception as exc:
        unit["tiff_io"]["error"] = f"{type(exc).__name__}: {exc}"
    report["unit"] = unit

    # ---- 异常路径：坏 JSON / 无 make_figure / 命令行参数缺失 ----
    try:
        bad_dir = work / "_bad_cases"
        if bad_dir.exists():
            shutil.rmtree(bad_dir)
        bad_dir.mkdir(parents=True)
        # 坏 JSON
        (bad_dir / "bad_req.json").write_text("{not valid json", encoding="utf-8")
        (bad_dir / "no_fig.py").write_text("x = 1\n", encoding="utf-8")
        (bad_dir / "crash_fig.py").write_text("def make_figure():\n    raise RuntimeError('boom')\n", encoding="utf-8")
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["MPLCONFIGDIR"] = str(work / ".mplconfig")
        for case, reqp, figp in [
            ("bad_json", bad_dir / "bad_req.json", str(example_fig)),
            ("no_make_figure", bad_dir / "bad_req.json", bad_dir / "no_fig.py"),
            ("crashing_figure", bad_dir / "bad_req.json", bad_dir / "crash_fig.py"),
        ]:
            if case == "bad_json":
                pass
            else:
                (bad_dir / f"{case}.json").write_text(json.dumps({
                    "file_name": "x.tiff", "format": "TIFF", "width_mm": 85, "height_mm": 60,
                    "dpi": 150, "color_mode": "RGB"}), encoding="utf-8")
                reqp = bad_dir / f"{case}.json"
            out = bad_dir / case
            out.mkdir(exist_ok=True)
            r = subprocess.run([sys.executable, str(HERE / "export_artwork.py"), str(reqp), str(figp), str(out)],
                               capture_output=True, text=True, env=env, timeout=120)
            res_path = out / "result.json"
            rec = {"rc": r.returncode, "result_exists": res_path.exists()}
            if res_path.exists():
                data = json.loads(res_path.read_text(encoding="utf-8"))
                rec["status"] = data.get("status")
                rec["error"] = (data.get("error") or "")[:200]
            unit["failure_paths"][case] = rec
    except Exception as exc:
        report["unit"].setdefault("failure_paths", {})["runner_error"] = f"{type(exc).__name__}: {exc}"

    all_ok = all(c.get("ok") for c in report["cases"])
    report["all_ok"] = all_ok
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
