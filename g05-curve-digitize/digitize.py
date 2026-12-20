#!/usr/bin/env python3
"""digitize.py - curve image -> recovered data + editable SVG.

Runtime contract (challenge G05):

    python3 digitize.py <image> <meta.json> <output_dir>

Inputs
    image      PNG or JPG curve plot (2-D line chart or vertical bar chart)
    meta.json  axis ticks / scale types / axis names / series (name, colour,
               chart type); field names are interpreted tolerantly
Outputs (in <output_dir>)
    data.csv               header ``series,x,y`` (values estimated from pixels)
    figure.svg             editable SVG: <text> labels + vector data objects
    result.json            case_id + output-contract fields + status/summary
    digitize_report.json   calibration provenance, warnings, limitations

Optional environment / flags
    --work DIR             directory for diagnostics (default /app/work or
                           <out>/../work); reads DIR/digitize_overrides.json
    --overrides FILE       explicit overrides JSON (see reference/troubleshooting.md)
    --input DIR            directory to auto-discover image/meta/case.json
    --no-diagnostics       skip the diagnostic overlay PNG
    --max-points N         cap on points per curve (default 400)

The exit code is 0 whenever result.json was written - even when the image
could not be decoded (status "degraded", metadata-only figure, empty data).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "scripts"))


def _emergency(out_dir, exc):
    """Last-resort writer so that result.json always exists."""
    import json
    import traceback
    out = Path(out_dir)
    try:
        out.mkdir(parents=True, exist_ok=True)
    except Exception:
        return
    try:
        (out / "data.csv").write_text("series,x,y\n", encoding="utf-8")
    except Exception:
        pass
    try:
        (out / "figure.svg").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<svg xmlns="http://www.w3.org/2000/svg" width="600" height="400" '
            'viewBox="0 0 600 400"><rect width="600" height="400" fill="#ffffff"/>'
            '<text x="20" y="40" font-size="14" fill="#b00020">digitize.py failed: '
            'see result.json / stderr</text></svg>\n', encoding="utf-8")
    except Exception:
        pass
    res = {"case_id": "unknown", "status": "error",
           "data_csv": "data.csv", "figure_svg": "figure.svg",
           "error": str(exc), "traceback": traceback.format_exc()[-2000:],
           "skill": {"name": "curve-image-digitizer", "version": "1.0"}}
    try:
        (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
    except Exception:
        pass


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(
        description="Digitize a curve image into data.csv + editable figure.svg")
    ap.add_argument("image", nargs="?", help="curve image (PNG/JPG)")
    ap.add_argument("meta", nargs="?", help="meta.json")
    ap.add_argument("outdir", nargs="?", help="output directory")
    ap.add_argument("--image", dest="image_opt")
    ap.add_argument("--meta", dest="meta_opt")
    ap.add_argument("--out", "--output", "--outdir", "--out-dir", dest="out_opt")
    ap.add_argument("--work", "--work-dir", "--workdir", dest="work", default=None)
    ap.add_argument("--overrides", default=None)
    ap.add_argument("--input", default="/input")
    ap.add_argument("--no-diagnostics", action="store_true")
    ap.add_argument("--max-points", type=int, default=None)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)

    image = a.image_opt or a.image
    meta = a.meta_opt or a.meta
    out = a.out_opt or a.outdir
    input_dir = a.input if (a.input and os.path.isdir(a.input)) else None
    if out is None:
        out = "/app/output" if os.path.isdir("/app/output") else "output"
    work = a.work
    if work is None:
        work = "/app/work" if os.path.isdir("/app/work") else str(Path(out).resolve().parent / "work")
    opts = {}
    if a.max_points:
        opts["max_points"] = a.max_points
    if a.no_diagnostics:
        opts["diagnostics"] = False
    try:
        import digitlib
        res = digitlib.run_digitize(
            image_path=image, meta_path=meta, out_dir=out, work_dir=work,
            overrides_path=a.overrides, input_dir=input_dir, options=opts)
    except Exception as exc:  # noqa: BLE001
        _emergency(out, exc)
        if not a.quiet:
            print("[digitize] FAILED: %s" % exc)
            import traceback
            traceback.print_exc()
        return 0
    if not a.quiet:
        print("[digitize] case_id=%s status=%s out=%s" % (res.get("case_id"), res.get("status"), out))
        for s in res.get("series") or []:
            print("  series %-24s %-8s points=%-4d color=%s" % (
                s.get("name"), s.get("type"), s.get("points"), s.get("color")))
        cal = res.get("calibration") or {}
        for ax in ("x", "y"):
            c = cal.get(ax) or {}
            print("  %s calibration: method=%s scale=%s residual=%s" % (
                ax, c.get("method"), c.get("scale"), c.get("residual")))
        svg = res.get("svg") or {}
        print("  figure.svg: text=%s vectors=%s raster_embedded=%s" % (
            svg.get("text_elements"), svg.get("vector_elements"), svg.get("raster_embedded")))
        for msg in res.get("warnings") or []:
            print("  warning: %s" % msg)
        print("  files:", ", ".join(res.get("files") or []))
    return 0


if __name__ == "__main__":
    sys.exit(main())
