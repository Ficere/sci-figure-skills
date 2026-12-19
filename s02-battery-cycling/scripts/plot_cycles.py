#!/usr/bin/env python3
"""电池充放电与循环性能作图。

用法（题目约定）:
    python3 plot_cycles.py <数据.csv> <要求.json> <输出目录>

产物:
    <输出目录>/figure.svg         充放电曲线 + 循环性能（双面板）
    <输出目录>/cycle_metrics.csv  逐循环指标（便于核对/复用）
    <输出目录>/result.json        统一约定（case_id / output_contract / 指标摘要）
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cycle_model as cm  # noqa: E402
import svgplot as sp  # noqa: E402
from spec_utils import load_json  # noqa: E402

C_CHARGE = "#1f77b4"
C_DISCHARGE = "#d62728"
C_CE = "#2ca02c"
C_BASE = "#6b7280"
C_MUTED = "#555555"
C_CYCLE = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#17becf", "#8c564b"]


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def cycle_ticks(x0, x1, target=6):
    if x1 <= x0:
        x1 = x0 + 1
    span = x1 - x0
    raw = span / max(1, target - 1)
    steps = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000]
    step = next((s for s in steps if s >= raw), 10 ** int(math.ceil(math.log10(raw))))
    start = int(math.ceil(x0 / step - 1e-9)) * step
    end = int(math.floor(x1 / step + 1e-9)) * step
    ticks = []
    t = start
    while t <= end + 1e-9:
        ticks.append(t)
        t += step
    if not ticks:
        ticks = [int(round(x0)), int(round(x1))]
    return ticks, step


def _corner_points(plot, points):
    """把数据点映射到像素，统计四个角落区域的点数。points: [(x, y)] 已在坐标轴坐标系（可用 sy 或 sy2）。"""
    if not points:
        return {"upper left": 0, "upper right": 0, "lower left": 0, "lower right": 0}
    counts = {"upper left": 0, "upper right": 0, "lower left": 0, "lower right": 0}
    bx, by, bw, bh = plot.x0, plot.y0, plot.w, plot.h
    for px, py in points:
        left = px < bx + bw * 0.42
        top = py < by + bh * 0.5
        key = ("upper " if top else "lower ") + ("left" if left else "right")
        counts[key] += 1
    return counts


def _best_loc(plot, points, prefer=("upper right", "lower left", "lower right", "upper left")):
    counts = _corner_points(plot, points)
    return min(prefer, key=lambda k: (counts.get(k, 0), prefer.index(k)))


def build_figure(model, cfg, case_id):
    recs = model["cycle_records"]
    profiles = model["profiles"]
    metrics = model["metrics"]
    units = model["units"]
    missing = model["missing"]
    warnings = model["warnings"]

    W = float(cfg.get("figure_width_px") or 1800.0)
    H = cfg.get("figure_height_px")
    layout = cfg.get("layout")
    if layout is None:
        if H is not None and H > W * 0.8:
            layout = "vertical"
        elif W < 1150:
            layout = "vertical"
        else:
            layout = "horizontal"
    if H is None:
        H = W * (0.98 if layout == "vertical" else 0.56)
    H = float(H)
    if cfg.get("aspect_ratio"):
        H = W * float(cfg["aspect_ratio"])
    W = max(480.0, W)
    H = max(420.0, H)

    s = clamp(min(W / 1800.0, H / (980.0 if layout == "vertical" else 760.0)), 0.55, 1.5)
    left = 108 * s
    right = 152 * s
    top = 92 * s
    bottom = 182 * s
    gap = 128 * s if layout == "vertical" else 124 * s
    if layout == "vertical":
        pw = W - left - right
        ph = (H - top - bottom - gap) / 2.0
        pa = (left, top, pw, ph)
        pb = (left, top + ph + gap, pw, ph)
    else:
        pw = (W - left - right - gap) / 2.0
        ph = H - top - bottom
        pa = (left, top, pw, ph)
        pb = (left + pw + gap, top, pw, ph)

    svg = sp.SVG(W, H, title=f"Battery charge–discharge and cycling performance ({case_id})",
                 desc=json.dumps({
                     "case_id": case_id, "metrics": metrics, "units": units,
                     "missing": missing, "warnings": warnings,
                 }, ensure_ascii=False))
    # 标题
    overall = cfg.get("title") or "Battery charge–discharge and cycling performance"
    svg.text(W / 2, 34 * s, overall, size=21 * s, anchor="middle", weight="bold", fill=sp.INK)

    # ================= panel (a): charge–discharge profiles =================
    xmax_prof = 0.0
    vmin, vmax = None, None
    for p in profiles:
        for phase in ("charge", "discharge"):
            for x, y in p.get(phase, []):
                xmax_prof = max(xmax_prof, x)
                vmin = y if vmin is None else min(vmin, y)
                vmax = y if vmax is None else max(vmax, y)
    if xmax_prof <= 0:
        xmax_prof = 1.0
    if vmin is None:
        vmin, vmax = 0.0, 1.0
    vpad = max(0.05, (vmax - vmin) * 0.08)
    ylim_a = [vmin - vpad, vmax + vpad]
    xlim_a = [0.0, xmax_prof * 1.06]
    pa_obj = sp.Plot(svg, pa[0], pa[1], pa[2], pa[3], xlim_a, ylim_a,
                     xlabel=units["capacity_axis_label"], ylabel="Voltage (V)",
                     title="(a) Charge–discharge profiles", grid=True)
    pa_obj.draw_axes()

    cycle_order = [p["cycle"] for p in profiles]
    prof_entries = []
    prof_points = []
    for p in profiles:
        ci = cycle_order.index(p["cycle"]) if p["cycle"] in cycle_order else 0
        color = C_CYCLE[ci % len(C_CYCLE)]
        for phase in ("charge", "discharge"):
            pts = p.get(phase) or []
            if not pts:
                continue
            xs = [pt[0] for pt in pts]
            ys = [pt[1] for pt in pts]
            dash = None if phase == "charge" else "7 5"
            pa_obj.line_series(xs, ys, color=color, sw=2.4 * s if phase == "charge" else 2.2 * s,
                               dash=dash, markers=None,
                               label=f"c{p['cycle']}-{phase}",
                               attrs=f' data-cycle="{p["cycle"]}" data-phase="{phase}"', zorder=3)
            for x, y in zip(xs, ys):
                prof_points.append((pa_obj.sx(x), pa_obj.sy(y)))
        prof_entries.append((f"Cycle {p['cycle']}", "line", color, None))
    if not profiles:
        svg.text(pa[0] + pa[2] / 2, pa[1] + pa[3] / 2, "No charge/discharge profile data",
                 size=15 * s, anchor="middle", fill=C_MUTED)
    # 曲线说明：实线充电 / 虚线放电；循环颜色图例排在面板下方（避免压住交叉曲线）
    pa_obj.legend_row(prof_entries, center_x=pa[0] + pa[2] / 2, y=pa[1] + pa[3] + 86 * s, size=12.8 * s)
    svg.text(pa[0] + pa[2] / 2, pa[1] + pa[3] + 110 * s, "Solid: charge    Dashed: discharge",
             size=12.2 * s, anchor="middle", fill=C_MUTED)
    loc_a = "below-panel (row)"

    # ================= panel (b): cycling performance =================
    cycles = [r["cycle"] for r in recs]
    charge = [r["charge_capacity"] for r in recs]
    discharge = [r["discharge_capacity"] for r in recs]
    ce = [r["ce_percent"] for r in recs]
    xmin_b, xmax_b = min(cycles), max(cycles)
    if cfg.get("plot_start_cycle") is not None:
        xmin_b = min(xmin_b, cfg["plot_start_cycle"])
    xlim_b = [xmin_b - 0.6, xmax_b + 0.6]
    if xlim_b[0] >= xlim_b[1]:
        xlim_b = [xmin_b - 1, xmax_b + 1]
    cap_vals = [v for v in charge + discharge if v is not None]
    if cap_vals:
        cmax = max(cap_vals)
        cmin = min(cap_vals)
        ylim_b = [0.0 if cmin >= 0 else cmin * 1.1, cmax * 1.12 if cmax > 0 else 1.0]
    else:
        ylim_b = [0.0, 1.0]
    if cap_vals and ylim_b[1] <= ylim_b[0]:
        ylim_b = [0.0, 1.0]
    ce_vals = [v for v in ce if v is not None]
    if ce_vals:
        y2hi = max(110.0, max(ce_vals) * 1.06)
        y2hi = math.ceil(y2hi / 10.0) * 10.0
        y2lo = 0.0
        if min(ce_vals) < -5:
            y2lo = math.floor(min(ce_vals) * 1.1 / 10.0) * 10.0
        y2lim = [y2lo, y2hi]
    else:
        y2lim = [0.0, 110.0]
    xticks_b, _step = cycle_ticks(xlim_b[0], xlim_b[1], target=6)
    pb_obj = sp.Plot(svg, pb[0], pb[1], pb[2], pb[3], xlim_b, ylim_b,
                     xlabel="Cycle number", ylabel=units["capacity_axis_label"],
                     title="(b) Cycling performance", grid=True,
                     xticks=xticks_b, x_decimals=0,
                     y2lim=y2lim, y2label="Coulombic efficiency (%)",
                     y2_decimals=0)
    pb_obj.y2lim = y2lim
    pb_obj.draw_axes()

    # 基线/目标竖线
    bl = metrics.get("baseline_cycle")
    if bl is not None and xlim_b[0] <= bl <= xlim_b[1]:
        xb = pb_obj.sx(bl)
        svg.line(xb, pb[0], xb, pb[0] + pb[3], stroke=C_BASE, sw=1.2, dash="3 4")
        svg.text(xb + 4, pb[1] + 16 * s, f"baseline {bl}", size=11.5 * s, fill=C_MUTED, anchor="start")
    tgt = metrics.get("target_cycle")
    if tgt is not None and xlim_b[0] < tgt <= xlim_b[1] and tgt != bl:
        xt = pb_obj.sx(tgt)
        svg.line(xt, pb[0], xt, pb[0] + pb[3], stroke="#9ca3af", sw=1.0, dash="1 5")
        svg.text(xt - 4, pb[1] + 16 * s, f"target {tgt}", size=11.5 * s, fill=C_MUTED, anchor="end")

    # 容量系列（左轴）；基容量类型画得更醒目
    basis = metrics.get("capacity_type")
    discharge_sw = 2.6 * s if basis == "discharge" else 2.0 * s
    charge_sw = 2.6 * s if basis == "charge" else 2.0 * s
    if any(v is not None for v in discharge):
        pb_obj.line_series(cycles, discharge, color=C_DISCHARGE, sw=discharge_sw, markers="circle",
                           marker_size=4.3 * s, label="discharge capacity",
                           attrs=' data-series="discharge_capacity"', zorder=4)
    if any(v is not None for v in charge):
        pb_obj.line_series(cycles, charge, color=C_CHARGE, sw=charge_sw, markers="square",
                           marker_size=4.0 * s, label="charge capacity",
                           attrs=' data-series="charge_capacity"', zorder=5)
    # CE（右轴）
    if any(v is not None for v in ce):
        pb_obj.line_series_y2(cycles, ce, color=C_CE, sw=2.0 * s, markers="triangle",
                              marker_size=4.4 * s, label="coulombic efficiency",
                              attrs=' data-series="coulombic_efficiency"')
    if not cap_vals and not ce_vals:
        svg.text(pb[0] + pb[2] / 2, pb[1] + pb[3] / 2, "No cycle data", size=15 * s,
                 anchor="middle", fill=C_MUTED)

    # 图例（b）
    b_entries = []
    if any(v is not None for v in discharge):
        b_entries.append(("Discharge capacity", "marker_circle", C_DISCHARGE, None))
    if any(v is not None for v in charge):
        b_entries.append(("Charge capacity", "marker_square", C_CHARGE, None))
    if ce_vals:
        b_entries.append(("Coulombic efficiency", "marker_triangle", C_CE, None))
    b_points = [(pb_obj.sx(x), pb_obj.sy(y)) for x, y in zip(cycles, discharge) if y is not None]
    b_points += [(pb_obj.sx(x), pb_obj.sy(y)) for x, y in zip(cycles, charge) if y is not None]
    if ce_vals:
        b_points += [(pb_obj.sx(x), pb_obj.sy2(y)) for x, y in zip(cycles, ce) if y is not None]
    loc_b = _best_loc(pb_obj, b_points)
    if b_entries:
        pb_obj.legend(b_entries, loc=loc_b, size=13 * s, pad=9 * s)

    # ================= 脚注：口径/保持率/缺失 =================
    _ce_num = "dis" if metrics["ce_numerator"] == "discharge" else "chg"
    _ce_den = "dis" if metrics["ce_denominator"] == "discharge" else "chg"
    footnote1 = (f"Capacity basis: {basis} {('specific ' if metrics['capacity_unit'] == 'mAh/g' else '')}"
                 f"capacity ({metrics['capacity_unit']})   |   "
                 f"CE = Q_{_ce_num}/Q_{_ce_den} × 100%   |   "
                 f"Retention vs cycle {bl}: {_fmt_pct(metrics.get('retention_at_target_percent'))} at cycle "
                 f"{metrics.get('target_cycle_evaluated') if metrics.get('target_cycle_evaluated') is not None else '—'}")
    note2_parts = []
    if missing.get("incomplete_cycles"):
        miss_txt = ", ".join(f"{m['cycle']}({'/'.join(m['missing'])})" for m in missing["incomplete_cycles"][:12])
        extra = "…" if len(missing["incomplete_cycles"]) > 12 else ""
        if missing["policy"] == "gap":
            note2_parts.append(f"Missing data: {miss_txt}{extra} (shown as gaps, not interpolated)")
        elif missing["policy"] == "interpolate":
            note2_parts.append(f"Interpolated cycles: {', '.join(map(str, missing.get('interpolated_cycles') or [])) or '—'}")
        elif missing["policy"] == "drop":
            note2_parts.append(f"Dropped incomplete cycles: {', '.join(map(str, missing.get('dropped_cycles') or []))}")
        elif missing["policy"] == "hold":
            note2_parts.append(f"Forward-filled cycles: {', '.join(map(str, missing.get('held_cycles') or []))}")
    else:
        note2_parts.append("No missing charge/discharge cycles in range")
    note2_parts.append(f"baseline: cycle {bl} = {_fmt_num(metrics.get('baseline_capacity'))} {metrics['capacity_unit']}")
    if metrics.get("mean_ce_percent") is not None:
        note2_parts.append(f"mean CE {metrics['mean_ce_percent']:.2f}%")
    footnote2 = "   |   ".join(note2_parts)
    y_f1 = H - 46 * s
    y_f2 = H - 24 * s
    svg.text(left, y_f1, footnote1, size=12.2 * s, fill=sp.INK, anchor="start")
    svg.text(left, y_f2, footnote2, size=11.8 * s, fill=C_MUTED, anchor="start")

    return svg, {"panel_a": pa, "panel_b": pb, "layout": layout, "size_px": [W, H],
                 "legend_locations": {"a": loc_a, "b": loc_b}}


def _fmt_num(v, dec=1):
    if v is None:
        return "—"
    return f"{v:.{dec}f}"


def _fmt_pct(v):
    if v is None:
        return "—"
    return f"{v:.1f}%"


# --------------------------------------------------------------------------
# result.json 契约
# --------------------------------------------------------------------------
def find_case_contract(cfg_path: Path, data_path: Path):
    cands = [Path("/input/case.json"), Path("/input/task.json"),
             cfg_path.parent / "case.json", cfg_path.parent.parent / "case.json",
             data_path.parent / "case.json", Path("/app/input/case.json")]
    seen = []
    for p in cands:
        if p in seen or not p.exists():
            continue
        seen.append(p)
        try:
            data = load_json(str(p))
        except Exception:
            continue
        if isinstance(data, dict) and ("output_contract" in data or "case_id" in data):
            return data, str(p)
    return None, None


def fill_contract(contract, figure_name="figure.svg", extra_names=None):
    filled = {}
    if isinstance(contract, dict):
        items = list(contract.items())
    elif isinstance(contract, list):
        items = [(str(x), x) for x in contract]
    else:
        return filled
    for name, spec in items:
        kn = str(name).lower().replace("-", "_")
        value = None
        if isinstance(spec, dict):
            for k in ("value", "path", "file"):
                if isinstance(spec.get(k), str):
                    value = spec[k]
                    break
        elif isinstance(spec, str) and any(spec.lower().endswith(e) for e in
                                            (".svg", ".png", ".json", ".csv", ".md", ".pdf")):
            value = spec
        if value is None:
            if "figure" in kn or "svg" in kn or "plot" in kn or "output" in kn or "artwork" in kn:
                value = figure_name
            elif "result" in kn:
                value = "result.json"
            elif "metric" in kn or "csv" in kn:
                value = "cycle_metrics.csv"
            elif "preview" in kn or "png" in kn:
                value = None
            else:
                value = figure_name
        if value is not None:
            filled[name] = value
    return filled


def write_metrics_csv(path: Path, recs, unit_label):
    unit_tag = unit_label.replace("/", "_").replace("⁻", "-")
    header = ["cycle", f"charge_capacity_{unit_tag}", f"discharge_capacity_{unit_tag}",
              "ce_percent", "retention_percent", f"capacity_used_{unit_tag}",
              "complete", "missing"]
    lines = [",".join(header)]
    for r in recs:
        complete = r["charge_capacity"] is not None and r["discharge_capacity"] is not None
        row = [r["cycle"],
               "" if r["charge_capacity"] is None else f"{r['charge_capacity']:.6f}",
               "" if r["discharge_capacity"] is None else f"{r['discharge_capacity']:.6f}",
               "" if r.get("ce_percent") is None else f"{r['ce_percent']:.4f}",
               "" if r.get("retention_percent") is None else f"{r['retention_percent']:.4f}",
               "" if r.get("capacity_used") is None else f"{r['capacity_used']:.6f}",
               "1" if complete else "0",
               "|".join(r.get("missing") or [])]
        lines.append(",".join(str(x) for x in row))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="Plot battery charge-discharge and cycling performance")
    ap.add_argument("csv_path", help="battery test records CSV")
    ap.add_argument("requirements", help="plot configuration JSON")
    ap.add_argument("outdir", help="output directory")
    args = ap.parse_args(argv)

    csv_path = Path(args.csv_path).resolve()
    cfg_path = Path(args.requirements).resolve()
    out_dir = Path(args.outdir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    started = now_iso()

    result = {
        "case_id": None,
        "status": "failed",
        "started_at": started,
        "data_csv": str(csv_path),
        "config_source": str(cfg_path),
        "output_dir": str(out_dir),
        "figure": "figure.svg",
        "figure_svg": "figure.svg",
        "metrics_csv": "cycle_metrics.csv",
        "outputs": [],
        "limitations": [],
    }
    try:
        if not csv_path.exists():
            raise FileNotFoundError(f"CSV not found: {csv_path}")
        if not cfg_path.exists():
            raise FileNotFoundError(f"config JSON not found: {cfg_path}")
        data = load_json(str(cfg_path))
        cfg = cm.resolve_config(data, str(cfg_path))
        case_data, case_path = find_case_contract(cfg_path, csv_path)
        case_id = cfg.get("case_id")
        if isinstance(case_data, dict):
            case_id = case_data.get("case_id") or case_id
        case_id = str(case_id or cfg_path.stem)
        result["case_id"] = case_id
        if case_path:
            result["case_contract_source"] = case_path

        table = cm.read_csv_text(str(csv_path))
        model = cm.compute(table, cfg)
        svg, layout_meta = build_figure(model, cfg, case_id)
        fig_path = out_dir / "figure.svg"
        sp.save_svg(svg, str(fig_path))
        csv_out = out_dir / "cycle_metrics.csv"
        write_metrics_csv(csv_out, model["cycle_records"], model["metrics"]["capacity_unit"])

        preview_name = None
        preview_method = None
        try:
            from render_preview import render_svg_to_png
            prev = render_svg_to_png(fig_path, out_dir / "preview.png")
            if prev:
                preview_name = "preview.png"
                preview_method = "built-in Pillow rasterizer (approximate preview; vector SVG is the deliverable)"
        except Exception as exc:
            preview_name = None
            preview_method = f"preview unavailable: {type(exc).__name__}"

        metrics = model["metrics"]
        recs = model["cycle_records"]
        series = {
            "cycle": [r["cycle"] for r in recs],
            "charge_capacity": [r["charge_capacity"] for r in recs],
            "discharge_capacity": [r["discharge_capacity"] for r in recs],
            "ce_percent": [r.get("ce_percent") for r in recs],
            "retention_percent": [r.get("retention_percent") for r in recs],
            "capacity_used": [r.get("capacity_used") for r in recs],
        }
        cfg_public = {k: v for k, v in cfg.items() if k not in ("colors",)}
        result.update({
            "status": "completed",
            "figure": "figure.svg",
            "figure_svg": "figure.svg",
            "metrics_csv": "cycle_metrics.csv",
            "preview": preview_name,
            "preview_method": preview_method,
            "outputs": ["figure.svg", "cycle_metrics.csv", "result.json"] + ([preview_name] if preview_name else []),
            "absolute_paths": {
                "figure": str(fig_path), "figure_svg": str(fig_path),
                "metrics_csv": str(csv_out), "result": str(out_dir / "result.json"),
                **({"preview": str(out_dir / preview_name)} if preview_name else {}),
            },
            "figure_size_px": layout_meta["size_px"],
            "layout": layout_meta["layout"],
            "config": cfg_public,
            "units": model["units"],
            "metrics": metrics,
            "series": series,
            "cycles": recs,
            "profiles": model["profiles"],
            "missing": model["missing"],
            "warnings": model["warnings"],
            "data_summary": model["data_summary"],
            "limitations": [],
            "finished_at": now_iso(),
            # 便于直接读取的顶层别名
            "capacity_type": metrics["capacity_type"],
            "capacity_unit": metrics["capacity_unit"],
            "ce_definition": metrics["ce_definition"],
            "baseline_cycle": metrics["baseline_cycle"],
            "target_cycle": metrics["target_cycle"],
            "retention_percent": metrics["retention_at_target_percent"],
        })
        if case_data and isinstance(case_data.get("output_contract"), dict):
            filled = fill_contract(case_data["output_contract"])
            result["output_contract"] = case_data["output_contract"]
            result["contract_field_map"] = filled
            for k, v in filled.items():
                if k not in result or result.get(k) is None:
                    result[k] = v
        if model["warnings"]:
            result["limitations"] = list(model["warnings"])
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["traceback"] = traceback.format_exc()[-4000:]
        result["finished_at"] = now_iso()
        result["limitations"] = ["failed before a complete figure could be generated"]
        result["figure"] = None
        result["figure_svg"] = None
        result["metrics_csv"] = None
        result["outputs"] = []
        result.pop("preview", None)
        result.pop("absolute_paths", None)
        if result.get("case_id") is None:
            try:
                result["case_id"] = cfg_path.stem if cfg_path else "unknown"
            except Exception:
                result["case_id"] = "unknown"
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": result.get("status"),
        "figure": str(out_dir / "figure.svg"),
        "result": str(out_dir / "result.json"),
        "error": result.get("error"),
        "metrics": result.get("metrics"),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
