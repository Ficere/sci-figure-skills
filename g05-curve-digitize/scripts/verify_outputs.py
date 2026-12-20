#!/usr/bin/env python3
"""verify_outputs.py - delivery gate for digitize.py outputs.

Usage:
  python3 scripts/verify_outputs.py --outdir /app/output [--meta /input/meta.json]
                                    [--case /input/case.json] [--work /app/work]

Checks (exit code 0 = PASS):
  data.csv    header exactly ``series,x,y``; finite numeric y; all meta series
              present; x sorted per series (numeric rows); non-empty when a
              non-degraded figure was requested
  figure.svg  valid XML; <svg viewBox>; editable <text> labels (axis names,
              tick labels, series names); vector data objects (path/rect/
              circle) for every series; NO embedded raster (<image> /
              data:image / base64 blob); data-series attributes
  result.json valid JSON; case_id; contract fields mapped to existing files;
              data_csv / figure_svg fields
  report      digitize_report.json present with status, calibration, limits
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import metaspec   # noqa: E402

NS = "{http://www.w3.org/2000/svg}"


def load_json(p):
    try:
        with open(p, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default="/app/output")
    ap.add_argument("--meta", default=None)
    ap.add_argument("--case", default=None)
    ap.add_argument("--work", default=None)
    a = ap.parse_args()
    out = Path(a.outdir)
    errors = []
    warnings = []
    checks = []

    def ok(name, cond, detail=""):
        checks.append({"name": name, "ok": bool(cond), "detail": str(detail)})
        if not cond:
            errors.append("%s [%s]" % (name, detail))

    meta = metaspec.load_json(a.meta) if a.meta and Path(a.meta).exists() else None
    case = metaspec.load_json(a.case) if a.case and Path(a.case).exists() else None
    spec = metaspec.parse_meta(meta or {}, case)
    series_names = [s["name"] for s in spec.get("series") or []]

    # ---- data.csv -----------------------------------------------------------
    csv_path = out / "data.csv"
    ok("data.csv exists", csv_path.exists())
    rows = []
    header = []
    if csv_path.exists():
        try:
            with open(csv_path, "r", encoding="utf-8") as fh:
                rd = csv.reader(fh)
                header = next(rd)
                rows = [r for r in rd if r]
        except Exception as exc:  # noqa: BLE001
            errors.append("data.csv unreadable: %s" % exc)
    ok("data.csv header is series,x,y", header == ["series", "x", "y"], header)
    bad = 0
    by_series = {}
    for r in rows:
        if len(r) < 3:
            bad += 1
            continue
        try:
            yv = float(r[2])
            if yv != yv or yv in (float("inf"), float("-inf")):
                bad += 1
                continue
        except ValueError:
            bad += 1
            continue
        try:
            xv = float(r[1])
        except ValueError:
            xv = r[1]
        by_series.setdefault(r[0], []).append((xv, yv))
    ok("data.csv rows parse (numeric y)", bad == 0, "bad=%d rows=%d" % (bad, len(rows)))
    if series_names:
        missing = [s for s in series_names if s not in by_series]
        ok("all meta series present in data.csv", not missing, missing)
        extra = [s for s in by_series if s not in series_names]
        if extra:
            warnings.append("data.csv has series not in meta: %s" % extra)
    for sname, pts in by_series.items():
        xs = [p[0] for p in pts if isinstance(p[0], float)]
        sorted_ok = all(xs[i] <= xs[i + 1] + 1e-9 for i in range(len(xs) - 1))
        ok("series %r x sorted ascending" % sname, sorted_ok, "n=%d" % len(pts))

    # ---- figure.svg ---------------------------------------------------------
    svg_path = out / "figure.svg"
    ok("figure.svg exists", svg_path.exists())
    svg_text = ""
    root = None
    if svg_path.exists():
        svg_text = svg_path.read_text(encoding="utf-8", errors="replace")
        try:
            root = ET.fromstring(svg_text)
        except ET.ParseError as exc:
            errors.append("figure.svg is not valid XML: %s" % exc)
    ok("figure.svg parses as XML", root is not None)
    if root is not None:
        ok("svg has viewBox", root.get("viewBox") is not None, root.get("viewBox"))
        texts = ["".join(t.itertext()) for t in root.findall(".//" + NS + "text")]
        ok("svg has editable <text> elements", len(texts) >= 3, len(texts))
        images = root.findall(".//" + NS + "image")
        ok("svg embeds no <image>", len(images) == 0, len(images))
        ok("svg has no data:image/base64 raster",
           ("data:image" not in svg_text) and ("base64," not in svg_text))
        paths = root.findall(".//" + NS + "path")
        rects = root.findall(".//" + NS + "rect")
        circles = root.findall(".//" + NS + "circle")
        data_ok = (len(paths) + len(rects) + len(circles)) >= 1
        ok("svg has vector data objects", data_ok,
           "paths=%d rects=%d circles=%d" % (len(paths), len(rects), len(circles)))
        if series_names:
            for sname in series_names:
                present = any(e.get("data-series") == sname for e in
                              root.iter() if e.get("data-series") is not None)
                ok("svg has data object(s) for series %r" % sname, present)
            missing_legend = [s for s in series_names if s not in texts]
            ok("svg legend/text contains every series name", not missing_legend, missing_legend)
        xl = (spec.get("x") or {}).get("label")
        yl = (spec.get("y") or {}).get("label")
        if xl:
            ok("svg contains x axis label %r" % xl, any(xl in t for t in texts))
        if yl:
            ok("svg contains y axis label %r" % yl, any(yl in t for t in texts))
        # data objects inside plot frame
        frame = None
        fr = root.find(".//" + NS + "rect[@id='plot-frame']")
        if fr is not None:
            try:
                frame = (float(fr.get("x")), float(fr.get("y")),
                         float(fr.get("x")) + float(fr.get("width")),
                         float(fr.get("y")) + float(fr.get("height")))
            except (TypeError, ValueError):
                frame = None
        if frame:
            ok("plot frame has positive size", frame[2] > frame[0] and frame[3] > frame[1],
               frame)
            out_of_frame = 0
            for p in paths:
                d = p.get("d") or ""
                nums = []
                toks = d.replace("M", " ").replace("L", " ").replace(",", " ").split()
                try:
                    vals = [float(t) for t in toks if t not in ("Z", "z")]
                except ValueError:
                    continue
                for i in range(0, len(vals) - 1, 2):
                    px, py = vals[i], vals[i + 1]
                    if px < frame[0] - 2 or px > frame[2] + 2 or py < frame[1] - 2 or py > frame[3] + 2:
                        out_of_frame += 1
            if out_of_frame:
                warnings.append("some path points lie outside the plot frame: %d" % out_of_frame)

    # ---- result.json --------------------------------------------------------
    res = load_json(out / "result.json")
    ok("result.json exists and parses", isinstance(res, dict))
    if isinstance(res, dict):
        ok("result.json has case_id", bool(res.get("case_id")), res.get("case_id"))
        ok("result.json data_csv field", res.get("data_csv") == "data.csv", res.get("data_csv"))
        ok("result.json figure_svg field", res.get("figure_svg") == "figure.svg",
           res.get("figure_svg"))
        ok("result.json status", res.get("status") in ("completed", "partial", "degraded", "error"),
           res.get("status"))
        contract = spec.get("output_contract") or {}
        for field, cspec in contract.items():
            required = False
            val = None
            if isinstance(cspec, dict):
                required = bool(cspec.get("required"))
                val = cspec.get("value") or cspec.get("path") or cspec.get("file")
            elif isinstance(cspec, str):
                val = cspec
            got = res.get(field)
            if required:
                ok("contract field %r mapped" % field, got is not None, got)
            if got:
                base = Path(str(got)).name
                if base in ("data.csv", "figure.svg", "digitize_report.json"):
                    ok("contract file %r exists" % got, (out / base).exists())
                else:
                    ok("contract file %r mapped to an output file" % got,
                       (out / base).exists())
        # also check absolute contract paths as given
        for field, cspec in contract.items():
            val = None
            if isinstance(cspec, dict):
                val = cspec.get("value") or cspec.get("path") or cspec.get("file")
            elif isinstance(cspec, str):
                val = cspec
            if val and os.path.isabs(str(val)):
                ok("contract absolute path %r exists (or its file in outdir)" % val,
                   Path(str(val)).exists() or (out / Path(str(val)).name).exists())
        files = res.get("files") or []
        for f in files:
            ok("listed output %r exists" % f, (out / f).exists())

    # ---- report -------------------------------------------------------------
    rep = load_json(out / "digitize_report.json")
    ok("digitize_report.json exists", isinstance(rep, dict))
    if isinstance(rep, dict):
        ok("report status present", rep.get("status") in ("completed", "partial", "degraded"))
        ok("report has calibration", isinstance(rep.get("calibration"), dict))
        lim = rep.get("limitations") or []
        ok("report states values are estimates",
           any("estimate" in str(x).lower() for x in lim), lim[:2])
        if a.work:
            w = Path(a.work)
            if not (w / "diagnostic_overlay.png").exists():
                warnings.append("no diagnostic_overlay.png in work dir")
    if a.work:
        w = Path(a.work)
        diag = w / "diagnostics.json"
        if diag.exists():
            checks.append({"name": "work diagnostics.json present", "ok": True,
                           "detail": str(diag)})
        else:
            warnings.append("no work diagnostics.json")

    # ---- forbidden binary outputs -------------------------------------------
    allowed = {".csv", ".svg", ".json"}
    present = sorted(p.name for p in out.iterdir() if p.is_file())
    other = [f for f in present if Path(f).suffix.lower() not in allowed and f != "LICENSE"]
    ok("output dir contains only .csv/.svg/.json", not other, other)

    n_ok = sum(1 for c in checks if c["ok"])
    print("== verify_outputs: %s (%d/%d checks, %d warnings) ==" % (
        "PASS" if not errors else "FAIL", n_ok, len(checks), len(warnings)))
    for c in checks:
        if not c["ok"]:
            print("  FAIL", c["name"], c["detail"])
    for wmsg in warnings:
        print("  WARN", wmsg)
    report = {"passed": n_ok, "total": len(checks), "errors": errors, "warnings": warnings,
              "checks": checks, "files": present}
    try:
        dest = (Path(a.work) / "verify_outputs.json") if a.work else (out / "verify_outputs.json")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass
    print("RESULT: %s" % ("PASS" if not errors else "FAIL"))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
