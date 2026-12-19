#!/usr/bin/env python3
"""本地自检（S02）：合成案例覆盖工步识别、单位换算、口径/基准/CE、缺失策略与异常路径。

运行： python3 scripts/selfcheck.py --work work --out work/selfcheck_report.json
合成数据仅用于自检，非隐藏/正式案例。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent


def write_csv(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows(rows)


def write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def run_case(name, work: Path, rows, cfg, timeout=180):
    d = work / name
    if d.exists():
        shutil.rmtree(d)
    (d / "out").mkdir(parents=True)
    write_csv(d / "data.csv", rows)
    write_json(d / "config.json", cfg)
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run([sys.executable, str(HERE / "plot_cycles.py"), str(d / "data.csv"),
                           str(d / "config.json"), str(d / "out")],
                          capture_output=True, text=True, env=env, timeout=timeout)
    info = {"name": name, "rc": proc.returncode, "stderr_tail": proc.stderr[-500:]}
    rp = d / "out" / "result.json"
    info["result_exists"] = rp.exists()
    if rp.exists():
        info["result"] = json.loads(rp.read_text(encoding="utf-8"))
    fp = d / "out" / "figure.svg"
    info["svg_exists"] = fp.exists()
    if fp.exists():
        try:
            ET.parse(fp)
            info["svg_xml_valid"] = True
        except Exception as exc:
            info["svg_xml_valid"] = False
            info["svg_error"] = str(exc)
                # 文本可读性抽查
        txt = fp.read_text(encoding="utf-8")
        info["svg_text_chars"] = len(txt)
        info["has_cycle_number_axis"] = "Cycle number" in txt
        info["has_capacity_axis"] = ("capacity" in txt.lower())
        info["has_discharge_series"] = 'data-series="discharge_capacity"' in txt
        info["has_charge_series"] = 'data-series="charge_capacity"' in txt
        info["has_ce_series"] = 'data-series="coulombic_efficiency"' in txt
    return info


def per_point_rows(n_cycles=12, missing_discharge=(6, 8), charge_mAh=1.2, ce_ratio=0.98, fade=0.012):
    rows = [["cycle", "step", "capacity_mAh", "voltage_V", "current_mA", "time_s"]]
    for cyc in range(1, n_cycles + 1):
        f = 1.0 - fade * (cyc - 1)
        chg = charge_mAh * f
        dis = chg * ce_ratio
        for i in range(7):
            k = i / 6
            rows.append([cyc, "CC_Chg", f"{chg * k:.5f}", f"{3.0 + 1.2 * k:.3f}", "0.5", cyc * 1000 + i * 10])
        if cyc not in missing_discharge:
            for i in range(7):
                k = i / 6
                rows.append([cyc, "CC_DChg", f"{dis * k:.5f}", f"{4.2 - 1.2 * k:.3f}", "-0.5", cyc * 1000 + 100 + i * 10])
    return rows


def close(a, b, tol=1e-3):
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(b)))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="work")
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    work = Path(args.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    report = {"work": str(work), "cases": [], "checks": [], "all_ok": False}

    def check(name, cond, detail=""):
        report["checks"].append({"check": name, "ok": bool(cond), "detail": str(detail)[:300]})

    # ---------------- A: per-point, cumulative, gap, target clip, baseline=1 ----------------
    cfg_a = {"case_id": "SC-A", "active_mass": 2.5, "active_mass_unit": "mg", "target_cycle": 10,
             "retention_baseline": 1, "capacity_type": "discharge",
             "ce_definition": "discharge/charge", "figure_width": 1600,
             "missing_policy": "gap", "profile_cycles": [1, 5, 10]}
    a = run_case("case_a", work, per_point_rows(), cfg_a)
    report["cases"].append({k: a.get(k) for k in ("name", "rc", "result_exists", "svg_exists", "svg_xml_valid")})
    if a.get("result") and a["result"].get("status") == "completed":
        m = a["result"]["metrics"]
        check("A.status", a["result"]["status"] == "completed")
        check("A.n_cycles", m["n_cycles"] == 10, m["n_cycles"])
        check("A.baseline_cycle", m["baseline_cycle"] == 1)
        check("A.baseline_capacity", close(m["baseline_capacity"], 470.4), m["baseline_capacity"])
        check("A.retention_target", close(m["retention_at_target_percent"], 89.1998), m["retention_at_target_percent"])
        check("A.ce_target", close(m["ce_at_target_percent"], 97.9998), m["ce_at_target_percent"])
        check("A.unit", m["capacity_unit"] == "mAh/g", m["capacity_unit"])
        check("A.profile_cycles", m["profile_cycles"] == [1, 5, 10], m["profile_cycles"])
        check("A.incomplete", [x["cycle"] for x in a["result"]["missing"]["incomplete_cycles"]] == [6, 8],
              a["result"]["missing"]["incomplete_cycles"])
        check("A.cycle_6_gap", a["result"]["cycles"][5]["discharge_capacity"] is None)
        check("A.svg_valid", a.get("svg_xml_valid"))
        check("A.svg_series", a.get("has_discharge_series") and a.get("has_charge_series") and a.get("has_ce_series"))
        check("A.svg_axes", a.get("has_cycle_number_axis") and a.get("has_capacity_axis"))
    else:
        check("A.completed", False, a.get("result", {}).get("error") if a.get("result") else "no result")

    # ---------------- B: summary CSV, unit row, mass mg, ratio charge/discharge, baseline max ----------------
    rows_b = [["Cycle", "Charge Capacity (mAh)", "Discharge Capacity (mAh)"],
              ["", "mAh", "mAh"],
              [1, 1.00, 0.95], [2, 1.00, 0.96], [3, 0.98, 0.94], [4, 0.96, 0.93], [5, 0.95, 0.92], [6, 0.94, 0.91]]
    cfg_b = {"case_id": "SC-B", "active_mass": 5, "active_mass_unit": "mg", "target_cycle": 5,
             "retention_baseline": "max", "capacity_type": "charge", "ce_definition": "charge/discharge",
             "figure_width": "9.5 in",
             "columns": {"cycle": "Cycle", "charge_capacity": "Charge Capacity (mAh)",
                         "discharge_capacity": "Discharge Capacity (mAh)"}}
    b = run_case("case_b", work, rows_b, cfg_b)
    report["cases"].append({k: b.get(k) for k in ("name", "rc", "result_exists", "svg_exists", "svg_xml_valid")})
    if b.get("result") and b["result"].get("status") == "completed":
        m = b["result"]["metrics"]
        check("B.n_cycles_target", m["n_cycles"] == 5, m["n_cycles"])
        check("B.charge_1", close(b["result"]["cycles"][0]["charge_capacity"], 200.0), b["result"]["cycles"][0]["charge_capacity"])
        check("B.baseline", m["baseline_cycle"] == 1 and close(m["baseline_capacity"], 200.0), (m["baseline_cycle"], m["baseline_capacity"]))
        check("B.retention", close(m["retention_at_target_percent"], 95.0), m["retention_at_target_percent"])
        check("B.ce_definition", m["ce_definition"] == "charge/discharge", m["ce_definition"])
        check("B.ce_target", close(m["ce_at_target_percent"], 103.2609, 1e-3), m["ce_at_target_percent"])
        check("B.basis", m["capacity_type"] == "charge", m["capacity_type"])
        check("B.unit_row_skipped", b["result"]["data_summary"]["unit_row_skipped"] is True)
        check("B.svg_valid", b.get("svg_xml_valid"))
    else:
        check("B.completed", False, b.get("result", {}).get("error") if b.get("result") else "no result")

    # ---------------- C: incremental uAh, mV, numeric steps, 0->1 numbering, ug mass ----------------
    rows_c = [["Cycle Index", "Step Type", "Capacity (µAh)", "Voltage (mV)", "Current (mA)"]]
    for cyc in range(0, 5):
        for i in range(10):
            rows_c.append([cyc, 1, 100, 3000 + i * 120, 0.5])
        for i in range(10):
            rows_c.append([cyc, 2, 90, 4200 - i * 120, -0.5])
    cfg_c = {"case_id": "SC-C", "active_mass": 2500, "active_mass_unit": "ug", "target_cycle": 4,
             "retention_baseline": "first", "capacity_type": "discharge", "figure_width": 1400,
             "capacity_counting": "incremental", "step_map": {"1": "charge", "2": "discharge"},
             "cycle_numbering": "1-based"}
    c = run_case("case_c", work, rows_c, cfg_c)
    report["cases"].append({k: c.get(k) for k in ("name", "rc", "result_exists", "svg_exists", "svg_xml_valid")})
    if c.get("result") and c["result"].get("status") == "completed":
        m = c["result"]["metrics"]
        check("C.cycle_numbering", m["cycle_min"] == 1 and m["cycle_max"] == 4, (m["cycle_min"], m["cycle_max"]))
        check("C.charge_specific", close(c["result"]["cycles"][0]["charge_capacity"], 400.0), c["result"]["cycles"][0]["charge_capacity"])
        check("C.discharge_specific", close(c["result"]["cycles"][0]["discharge_capacity"], 360.0), c["result"]["cycles"][0]["discharge_capacity"])
        check("C.ce", close(m["ce_at_target_percent"], 90.0), m["ce_at_target_percent"])
        check("C.voltage_mV", all(abs(p[1] - 3.0) < 1e-6 or 3.0 <= p[1] <= 4.2 for p in c["result"]["profiles"][0]["charge"]),
              c["result"]["profiles"][0]["charge"][:2] if c["result"]["profiles"] else None)
        check("C.mass_ug", close(c["result"]["units"]["mass_mg"], 2.5), c["result"]["units"]["mass_mg"])
        check("C.profile_x", abs(c["result"]["profiles"][0]["charge"][1][0] - 40.0) < 1e-6,
              c["result"]["profiles"][0]["charge"][:2] if c["result"]["profiles"] else None)
        check("C.svg_valid", c.get("svg_xml_valid"))
    else:
        check("C.completed", False, c.get("result", {}).get("error") if c.get("result") else "no result")

    # ---------------- D: separate charge/discharge columns, baseline=cycle 2, Q_dis/Q_chg ----------------
    rows_d = [["cycle", "state", "charge_capacity_mAh", "discharge_capacity_mAh", "voltage_V"]]
    for cyc in range(1, 5):
        chg = 1.0 * (1 - 0.01 * (cyc - 1))
        dis = chg * 0.95
        for i in range(6):
            k = i / 5
            rows_d.append([cyc, "charge", f"{chg * k:.5f}", "", f"{3.0 + 1.2 * k:.3f}"])
        for i in range(6):
            k = i / 5
            rows_d.append([cyc, "discharge", "", f"{dis * k:.5f}", f"{4.2 - 1.2 * k:.3f}"])
    cfg_d = {"case_id": "SC-D", "active_mass": 2, "active_mass_unit": "mg", "target_cycle": 3,
             "retention_baseline_cycle": 2, "capacity_type": "discharge", "ce_definition": "Q_dis/Q_chg",
             "figure_width": 1500}
    d = run_case("case_d", work, rows_d, cfg_d)
    report["cases"].append({k: d.get(k) for k in ("name", "rc", "result_exists", "svg_exists", "svg_xml_valid")})
    if d.get("result") and d["result"].get("status") == "completed":
        m = d["result"]["metrics"]
        check("D.baseline_cycle", m["baseline_cycle"] == 2, m["baseline_cycle"])
        check("D.baseline_capacity", close(m["baseline_capacity"], 470.25), m["baseline_capacity"])
        check("D.retention", close(m["retention_at_target_percent"], 98.9899, 1e-3), m["retention_at_target_percent"])
        check("D.ce", close(m["ce_at_target_percent"], 95.0), m["ce_at_target_percent"])
        check("D.charge_1", close(d["result"]["cycles"][0]["charge_capacity"], 500.0), d["result"]["cycles"][0]["charge_capacity"])
        check("D.profiles", m["profile_cycles"] == [1, 2, 3], m["profile_cycles"])
        check("D.svg_valid", d.get("svg_xml_valid"))
    else:
        check("D.completed", False, d.get("result", {}).get("error") if d.get("result") else "no result")

    # ---------------- E1: interpolate; E2: drop ----------------
    cfg_e1 = dict(cfg_a, case_id="SC-E1", missing_policy="interpolate")
    e1 = run_case("case_e1", work, per_point_rows(), cfg_e1)
    if e1.get("result") and e1["result"].get("status") == "completed":
        r = e1["result"]
        check("E1.interpolated", r["missing"]["interpolated_cycles"] == [6, 8], r["missing"]["interpolated_cycles"])
        c6 = [x for x in r["cycles"] if x["cycle"] == 6][0]
        check("E1.cycle6_filled", c6["discharge_capacity"] is not None and close(c6["ce_percent"], 98.0, 5e-3),
              (c6["discharge_capacity"], c6["ce_percent"]))
        check("E1.complete", r["metrics"]["n_complete_cycles"] == 10, r["metrics"]["n_complete_cycles"])
        check("E1.svg_valid", e1.get("svg_xml_valid"))
    else:
        check("E1.completed", False, e1.get("result", {}).get("error") if e1.get("result") else "no result")

    cfg_e2 = dict(cfg_a, case_id="SC-E2", missing_policy="drop")
    e2 = run_case("case_e2", work, per_point_rows(), cfg_e2)
    if e2.get("result") and e2["result"].get("status") == "completed":
        r = e2["result"]
        check("E2.dropped", r["missing"]["dropped_cycles"] == [6, 8], r["missing"]["dropped_cycles"])
        c6 = [x for x in r["cycles"] if x["cycle"] == 6][0]
        check("E2.cycle6_none", c6["charge_capacity"] is None and c6["discharge_capacity"] is None,
              (c6["charge_capacity"], c6["discharge_capacity"]))
        check("E2.complete", r["metrics"]["n_complete_cycles"] == 8, r["metrics"]["n_complete_cycles"])
        check("E2.svg_valid", e2.get("svg_xml_valid"))
    else:
        check("E2.completed", False, e2.get("result", {}).get("error") if e2.get("result") else "no result")

    # ---------------- F: failure paths still produce result.json ----------------
    # F1: no capacity column
    f1 = run_case("case_f1", work, [["cycle", "voltage"], [1, 3.2], [2, 3.3]], {"case_id": "SC-F1", "figure_width": 1200})
    check("F1.failed_result", f1.get("result_exists") and f1.get("result", {}).get("status") == "failed",
          f1.get("result", {}).get("error"))
    report["cases"].append({k: f1.get(k) for k in ("name", "rc", "result_exists")})
    # F2: bad config json (manually write invalid)
    d2 = work / "case_f2"
    if d2.exists():
        shutil.rmtree(d2)
    (d2 / "out").mkdir(parents=True)
    write_csv(d2 / "data.csv", [["cycle", "capacity_mAh", "voltage_V"], [1, 1.0, 3.2]])
    (d2 / "config.json").write_text("{bad", encoding="utf-8")
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    subprocess.run([sys.executable, str(HERE / "plot_cycles.py"), str(d2 / "data.csv"), str(d2 / "config.json"),
                    str(d2 / "out")], capture_output=True, text=True, env=env)
    r2p = d2 / "out" / "result.json"
    ok2 = r2p.exists() and json.loads(r2p.read_text(encoding="utf-8")).get("status") == "failed"
    check("F2.bad_json_result", ok2, json.loads(r2p.read_text(encoding="utf-8")).get("error") if r2p.exists() else "no result")
    report["cases"].append({"name": "case_f2", "result_exists": r2p.exists(), "status": "failed" if ok2 else "?"})

    # ---------------- G: determinism (same input twice -> identical SVG) ----------------
    a2 = run_case("case_a_repeat", work, per_point_rows(), cfg_a)
    f1p = work / "case_a" / "out" / "figure.svg"
    f2p = work / "case_a_repeat" / "out" / "figure.svg"
    same = f1p.exists() and f2p.exists() and f1p.read_bytes() == f2p.read_bytes()
    check("G.deterministic_svg", same)
    report["cases"].append({"name": "case_a_repeat", "svg_identical": same})

    report["all_ok"] = all(c["ok"] for c in report["checks"])
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if report["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
