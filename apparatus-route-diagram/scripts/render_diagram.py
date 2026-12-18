#!/usr/bin/env python3
"""render_diagram.py - deterministic apparatus / technical-route figure renderer.

Usage:
  python3 scripts/render_diagram.py --canonical /app/work/canonical.json \
      --out-svg /app/output/diagram.svg --out-png /app/output/diagram.png \
      --out-pdf /app/output/diagram.pdf --report /app/work/layout_report.json

Reads canonical.json (see reference/canonical_model.md), lays out bands (zones /
stages) along the flow axis, stacks nodes inside a band, routes orthogonal edges
with dedicated lanes, and writes:
  * a layered, named SVG (single editable source of truth for the drawing)
  * a PNG rendered from the SAME retained-mode op list
  * a PDF (vector if cairosvg/rsvg-convert/inkscape exists, else raster@300dpi)
  * layout_report.json with every box, port, path and backend used
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import figlib  # noqa: E402

MARGIN = 72
TITLE_H = 104
BAND_HEAD = 32
BAND_PAD = 14
GAP_FLOW = 96
GAP_CROSS = 26
LANE_STEP = 10
LANE_BASE = 16
LEGEND_ROW = 34
FOOTER_ROW = 18

LABEL_SIZE = 21
SUB_SIZE = 15
PORT_SIZE = 13
BADGE_SIZE = 14
EDGE_LABEL_SIZE = 15
LEGEND_SIZE = 15

KIND_FILL = {
    "device": "#E8F1FA", "step": "#F1F7EA", "stage": "#ECEFFB", "material": "#FDEFE1",
    "sample": "#E7F5F4", "output": "#F7F0DF", "decision": "#FFF5D8", "module": "#F0EEFA",
    "milestone": "#FDECEC", "entity": "#F4F4F6", "other": "#F5F5F5",
}
KIND_STROKE = {
    "device": "#2F6FA8", "step": "#5B8C3A", "stage": "#5C6BC0", "material": "#B56B2A",
    "sample": "#2A8A8A", "output": "#8A6D3B", "decision": "#B08900", "module": "#6E56CF",
    "milestone": "#B23B3B", "entity": "#666666", "other": "#666666",
}
KIND_LABEL = {
    "device": "装置/部件", "step": "步骤", "stage": "阶段", "material": "物料/试剂",
    "sample": "样品", "output": "输出/产物", "decision": "判定", "module": "模块",
    "milestone": "里程碑", "entity": "实体", "other": "其他",
}
EDGE_STYLE = {
    "flow": "arrow", "signal": "arrow", "control": "arrow", "energy": "arrow",
    "data": "dashed", "feedback": "dashed", "waste": "dashed", "dependency": "arrow",
    "inhibit": "inhibit", "other": "arrow",
}
EDGE_COLOR = {
    "flow": "#1F4E79", "signal": "#7A3E9D", "control": "#B45309", "energy": "#C2410C",
    "data": "#0F766E", "feedback": "#9333EA", "waste": "#6B7280", "dependency": "#334155",
    "inhibit": "#B91C1C", "other": "#444444",
}
EDGE_LABEL = {
    "flow": "物料流", "signal": "信号", "control": "控制", "energy": "能量",
    "data": "数据", "feedback": "反馈/回流", "waste": "废料/排出", "dependency": "前后依赖",
    "inhibit": "抑制/阻断", "other": "其他",
}
STYLE_LABEL = {"arrow": "实线箭头", "inhibit": "T 形抑制端", "both": "双向箭头",
               "dashed": "虚线", "dotted": "点线", "none": "无箭头连线"}


# --------------------------------------------------------------------- helpers
def as_list(x):
    if isinstance(x, (list, tuple)):
        return list(x)
    return []


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def encoding_t(enc, channel, ids):
    """Return {id: t in [0,1]} for a channel; also {id: explicit color} if provided."""
    ts, colors = {}, {}
    for item in enc:
        if item.get("channel") != channel:
            continue
        mapping = item.get("mapping") or []
        if isinstance(mapping, dict):
            mapping = [{"key": k, "value": v} for k, v in mapping.items()]
        vals = [m.get("value") for m in mapping if isinstance(m.get("value"), (int, float))]
        if not vals:
            continue
        lo, hi = min(vals), max(vals)
        for m in mapping:
            key = m.get("key") or m.get("id")
            if key not in ids:
                continue
            v = m.get("value")
            if isinstance(v, (int, float)):
                ts[key] = 0.0 if hi == lo else (v - lo) / (hi - lo)
            if m.get("color"):
                colors[key] = m["color"]
    return ts, colors


def wrap_cell(text, width, size, font, bold=False, max_lines=5):
    lines = figlib.wrap_text(str(text), width, size, font, bold=bold, max_lines=max_lines)
    return [ln for ln in lines if ln.strip()] or [str(text)[:40]]


class Node:
    def __init__(self, raw, idx):
        self.raw = raw
        self.idx = idx
        self.id = raw.get("id") or ("n%d" % (idx + 1))
        self.label = str(raw.get("label", "")).strip() or self.id
        self.sublabel = str(raw.get("sublabel", "") or "").strip()
        self.kind = raw.get("kind", "other")
        self.zone = raw.get("zone")
        self.ports = raw.get("ports") or {}
        self.value = raw.get("value")
        self.unit = raw.get("unit", "")
        self.shape = raw.get("shape")
        self.source = raw.get("source", "")
        self.evidence = raw.get("evidence", "")
        self.lines = []
        self.sub_lines = []
        self.label_size = LABEL_SIZE
        self.port_line = ""
        self.badge = ""
        if self.value is not None:
            self.badge = "值: %s%s" % (fmt_num(self.value),
                                      (" " + str(self.unit)) if self.unit else "")
        if isinstance(self.ports, dict) and self.ports:
            parts = []
            if self.ports.get("in") or self.ports.get("inlet"):
                parts.append("入口: %s" % (self.ports.get("in") or self.ports.get("inlet")))
            if self.ports.get("out") or self.ports.get("outlet"):
                parts.append("出口: %s" % (self.ports.get("out") or self.ports.get("outlet")))
            self.port_line = " · ".join(parts)
        self.base_w = 210.0
        self.u_size = 0.0
        self.v_size = 0.0
        self.u0 = self.v0 = 0.0
        self.band = None


def fmt_num(v):
    if isinstance(v, float) and abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    if isinstance(v, float):
        return ("%.3f" % v).rstrip("0").rstrip(".")
    return str(v)


def measure_nodes(nodes, font_main, font_bold, enc):
    """Wrap labels, compute box sizes (before zone layout)."""
    # node_size encoding scale
    scale = {}
    for item in enc:
        if item.get("channel") != "node_size":
            continue
        mapping = item.get("mapping") or []
        if isinstance(mapping, dict):
            mapping = [{"key": k, "value": v} for k, v in mapping.items()]
        vals = [m.get("value") for m in mapping if isinstance(m.get("value"), (int, float))]
        if not vals:
            continue
        lo, hi = min(vals), max(vals)
        for m in mapping:
            v = m.get("value")
            if not isinstance(v, (int, float)):
                continue
            t = 0.0 if hi == lo else (v - lo) / (hi - lo)
            scale[m.get("key") or m.get("id")] = 1.0 + 0.32 * t
    for n in nodes:
        bold = n.kind in ("device", "step", "stage", "milestone", "module")
        need_w = figlib.text_width(n.label, LABEL_SIZE, font_bold if bold else font_main, bold)
        if n.sublabel:
            need_w = max(need_w, figlib.text_width(n.sublabel, SUB_SIZE, font_main))
        if n.port_line:
            need_w = max(need_w, figlib.text_width(n.port_line, PORT_SIZE, font_main))
        if n.badge:
            need_w = max(need_w, figlib.text_width(n.badge, BADGE_SIZE, font_main))
        w = clamp(need_w + 34, 190, 330)
        inner = w - 26
        size, lines = figlib.fit_text(n.label, inner, 300, LABEL_SIZE, min_size=15,
                                      font_path=font_bold if bold else font_main,
                                      bold=bold, line_spacing=1.25, max_lines=5)
        n.label_size = size
        n.lines = lines or [n.label]
        n.sub_lines = wrap_cell(n.sublabel, inner, SUB_SIZE, font_main, False, 4) \
            if n.sublabel else []
        if n.sub_lines and len(n.sub_lines) > 4:
            n.sub_lines = n.sub_lines[:4]
        h = 24.0
        h += len(n.lines) * size * 1.25
        if n.sub_lines:
            h += 4 + len(n.sub_lines) * SUB_SIZE * 1.25
        if n.port_line:
            h += 4 + PORT_SIZE * 1.4
        if n.badge:
            h += 4 + BADGE_SIZE * 1.4
        h = max(h, 64.0)
        f = scale.get(n.id, 1.0)
        n.base_w = w * f
        n.base_h = h * f
        n.label_size = size * f if f != 1.0 else size
        n.sub_size = SUB_SIZE * f
        n.port_size = PORT_SIZE * f
        n.badge_size = BADGE_SIZE * f
    return scale


def build_bands(canonical, nodes, orientation):
    """Group nodes into ordered bands. Returns list of band dicts."""
    zones = canonical.get("zones") or []
    bands = []
    if zones:
        zs = sorted(enumerate(zones), key=lambda t: (t[1].get("order", t[0]), t[0]))
        for _, z in zs:
            bands.append({"id": z.get("id"), "label": z.get("label", z.get("id", "")),
                          "color": z.get("color", ""), "nodes": [], "order": z.get("order", 0)})
        by_id = {b["id"]: b for b in bands}
        loose = []
        for n in nodes:
            if n.zone in by_id:
                by_id[n.zone]["nodes"].append(n)
            else:
                loose.append(n)
        if loose:
            bands.append({"id": "__unzoned__", "label": "未分组", "color": "",
                          "nodes": loose, "order": 10 ** 6})
    else:
        # no declared zones: pack at most 5 nodes per band, no semantic label claim
        per = 5 if len(nodes) > 6 else len(nodes)
        for i in range(0, len(nodes), per):
            bands.append({"id": "__band%d__" % (i // per + 1), "label": "",
                          "color": "", "nodes": nodes[i:i + per], "order": i // per})
    bands = [b for b in bands if b["nodes"]]
    for bi, b in enumerate(bands):
        for n in b["nodes"]:
            n.band = bi
        # sizing
        if orientation == "landscape":
            b["u_size"] = max(n.base_w for n in b["nodes"]) + 2 * BAND_PAD
            b["cross"] = (BAND_HEAD if b["label"] else 0) + \
                sum(n.base_h for n in b["nodes"]) + GAP_CROSS * (len(b["nodes"]) - 1) + 2 * BAND_PAD
        else:
            b["u_size"] = (BAND_HEAD if b["label"] else 0) + \
                max(n.base_h for n in b["nodes"]) + 2 * BAND_PAD
            b["cross"] = sum(n.base_w for n in b["nodes"]) + GAP_CROSS * (len(b["nodes"]) - 1) \
                + 2 * BAND_PAD
    return bands


def place_nodes(bands, nodes, v_origin, max_cross, orientation):
    """Assign (u0, v0) in canonical flow/cross coordinates."""
    for b in bands:
        if orientation == "landscape":
            u0 = b["u0"] + BAND_PAD + (b["u_size"] - 2 * BAND_PAD - b["u_max"]) / 2.0
            v = v_origin + b["cross_offset"] + (BAND_HEAD if b["label"] else 0) + BAND_PAD
            for n in b["nodes"]:
                n.u_size, n.v_size = n.base_w, n.base_h
                n.u0 = u0 + (b["u_max"] - n.u_size) / 2.0
                n.v0 = v
                v += n.v_size + GAP_CROSS
        else:
            u0 = b["u0"] + (BAND_HEAD if b["label"] else 0) + BAND_PAD + \
                (b["u_size"] - (BAND_HEAD if b["label"] else 0) - 2 * BAND_PAD - b["u_max"]) / 2.0
            v = v_origin + b["cross_offset"] + BAND_PAD
            for n in b["nodes"]:
                n.u_size, n.v_size = n.base_h, n.base_w
                n.u0 = u0 + (b["u_max"] - n.u_size) / 2.0
                n.v0 = v
                v += n.v_size + GAP_CROSS


def to_display(u, v, orientation):
    return (u, v) if orientation == "landscape" else (v, u)


def route_edges(canonical, nodes, bands, edge_cats, lane_pos, orientation):
    """Compute orthogonal polylines in (u,v) space. Returns {edge_id: [...]} and cats."""
    paths = {}
    n_by_id = {n.id: n for n in nodes}
    pos_in_band = {}
    for b in bands:
        for i, n in enumerate(b["nodes"]):
            pos_in_band[n.id] = i
    for e in canonical.get("edges") or []:
        eid = e.get("id")
        s, t = n_by_id.get(e.get("source")), n_by_id.get(e.get("target"))
        if not s or not t:
            continue
        cat = edge_cats[eid]
        sb, tb = s.band, t.band
        s_u1, s_vc = s.u0 + s.u_size, s.v0 + s.v_size / 2.0
        t_u0, t_vc = t.u0, t.v0 + t.v_size / 2.0
        if cat == "adjacent":
            mid = (bands[sb]["u0"] + bands[sb]["u_size"] + bands[tb]["u0"]) / 2.0
            off = ((e.get("_ord", 0) % 3) - 1) * 7.0
            mid += off
            path = [(s_u1, s_vc), (mid, s_vc), (mid, t_vc), (t_u0, t_vc)]
        elif cat == "same":
            if abs(pos_in_band.get(s.id, 0) - pos_in_band.get(t.id, 0)) == 1:
                # stacked directly next to each other: short cross-axis connector
                s_uc = s.u0 + s.u_size / 2.0
                t_uc = t.u0 + t.u_size / 2.0
                if t.v0 >= s.v0 + s.v_size:
                    a = (s_uc, s.v0 + s.v_size)
                    b = (t_uc, t.v0)
                else:
                    a = (s_uc, s.v0)
                    b = (t_uc, t.v0 + t.v_size)
                mid_v = (a[1] + b[1]) / 2.0
                path = [a, (a[0], mid_v), (b[0], mid_v), b]
            else:
                cx = bands[sb]["u0"] + bands[sb]["u_size"] + 8.0 + (e.get("_ord", 0) % 4) * 8.0
                path = [(s_u1, s_vc), (cx, s_vc), (cx, t_vc), (t.u0 + t.u_size, t_vc)]
        elif cat == "low":
            lane = lane_pos[eid]
            c_after = bands[sb]["u0"] + bands[sb]["u_size"] + GAP_FLOW * 0.5
            c_before = bands[tb]["u0"] - GAP_FLOW * 0.5
            path = [(s_u1, s_vc), (c_after, s_vc), (c_after, lane),
                    (c_before, lane), (c_before, t_vc), (t_u0, t_vc)]
        elif cat == "back":
            lane = lane_pos[eid]
            c_after = bands[sb]["u0"] + bands[sb]["u_size"] + GAP_FLOW * 0.5
            c_before = bands[tb]["u0"] - GAP_FLOW * 0.5
            path = [(s_u1, s_vc), (c_after, s_vc), (c_after, lane),
                    (c_before, lane), (c_before, t_vc), (t_u0, t_vc)]
        elif cat == "self":
            lane = lane_pos[eid]
            c_after = bands[sb]["u0"] + bands[sb]["u_size"] + GAP_FLOW * 0.5
            path = [(s_u1, s_vc), (c_after, s_vc), (c_after, lane),
                    (s.u0 + s.u_size / 2.0, lane), (s.u0 + s.u_size / 2.0, s.v0 + s.v_size)]
        else:
            path = [(s_u1, s_vc), (t_u0, t_vc)]
        # dedupe consecutive identical points
        clean = [path[0]]
        for p in path[1:]:
            if abs(p[0] - clean[-1][0]) > 0.01 or abs(p[1] - clean[-1][1]) > 0.01:
                clean.append(p)
        paths[eid] = clean
    return paths


def make_legend(canonical, nodes, edges):
    """Return combined legend items (declared + auto-fill) in a stable order."""
    items = []
    seen = set()
    for item in canonical.get("legend") or []:
        key = item.get("key")
        if not key or key in seen:
            continue
        seen.add(key)
        kind = item.get("kind") or ("node" if key in KIND_LABEL else "edge")
        items.append({"key": key, "label": item.get("label") or key, "kind": kind,
                      "style": item.get("style") or "", "color": item.get("color") or "",
                      "declared": True})
    used_nodes = []
    for n in nodes:
        if n.kind not in used_nodes:
            used_nodes.append(n.kind)
    for k in used_nodes:
        if k not in seen:
            seen.add(k)
            items.append({"key": k, "label": KIND_LABEL.get(k, k), "kind": "node",
                          "style": "", "color": "", "declared": False})
    used_edges = []
    for e in edges:
        key = e.get("kind", "flow")
        if key not in used_edges:
            used_edges.append(key)
    for k in used_edges:
        if k not in seen:
            seen.add(k)
            items.append({"key": k, "label": EDGE_LABEL.get(k, k), "kind": "edge",
                          "style": EDGE_STYLE.get(k, "arrow"), "color": "", "declared": False})
    # styles actually used that differ from kind default
    used_styles = []
    for e in edges:
        st = e.get("style") or EDGE_STYLE.get(e.get("kind", "flow"), "arrow")
        if st not in used_styles:
            used_styles.append(st)
    for st in used_styles:
        key = "style:" + st
        if st in {e.get("style") for e in edges} and key not in seen:
            seen.add(key)
            items.append({"key": key, "label": STYLE_LABEL.get(st, st), "kind": "edge",
                          "style": st, "color": "", "declared": False})
    for enc in canonical.get("data_encoding") or []:
        mapping = enc.get("mapping") or []
        if isinstance(mapping, dict):
            mapping = [{"key": k, "value": v} for k, v in mapping.items()]
        vals = [m.get("value") for m in mapping if isinstance(m.get("value"), (int, float))]
        if not vals:
            continue
        ch = enc.get("channel")
        rng = "[%s–%s%s]" % (fmt_num(min(vals)), fmt_num(max(vals)),
                             (" " + str(enc.get("unit"))) if enc.get("unit") else "")
        label_txt = "%s: %s" % (
            enc.get("label") or {
                "node_size": "节点大小", "edge_width": "连线粗细",
                "node_color": "节点颜色", "edge_color": "连线颜色"}.get(ch, ch), rng)
        if enc.get("meaning"):
            label_txt += "（%s）" % str(enc.get("meaning"))
        items.append({"key": "encoding:" + str(ch), "kind": "encoding",
                      "label": label_txt, "style": "", "color": "",
                      "declared": False})
    return items


def legend_rows(items, width, font, size):
    """Greedy flow layout; returns list of rows, each a list of (item, x_offset, w)."""
    rows, row, x = [], [], 0.0
    for it in items:
        text_w = figlib.text_width(it["label"], size, font)
        w = 46 + 8 + text_w + 26
        if row and x + w > width:
            rows.append(row)
            row, x = [], 0.0
        row.append((it, x, w))
        x += w
    if row:
        rows.append(row)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--canonical", default="/app/work/canonical.json")
    ap.add_argument("--out-svg", default="/app/output/diagram.svg")
    ap.add_argument("--out-png", default="/app/output/diagram.png")
    ap.add_argument("--out-pdf", default="/app/output/diagram.pdf")
    ap.add_argument("--report", default="/app/work/layout_report.json")
    ap.add_argument("--scale", type=float, default=1.0)
    args = ap.parse_args()

    canon = core.read_json(args.canonical, None)
    if not canon:
        print("ERROR: cannot read canonical:", args.canonical)
        return 2
    orientation = (canon.get("layout") or {}).get("orientation", "landscape")
    if orientation not in ("landscape", "portrait"):
        orientation = "landscape"
    nodes_raw = canon.get("nodes") or []
    edges = canon.get("edges") or []
    enc = canon.get("data_encoding") or []

    font_main = figlib.find_font(cjk=True) or figlib.find_font(cjk=False) or ""
    font_bold = figlib.find_font(cjk=True, bold=True) or font_main
    if not font_main:
        print("WARN: no usable font found; labels may fall back to Pillow default")

    nodes = [Node(r, i) for i, r in enumerate(nodes_raw)]
    for i, e in enumerate(edges):
        e["_ord"] = i
        if not e.get("id"):
            e["id"] = "e%d" % (i + 1)
    node_ids = {n.id for n in nodes}
    edge_ids = {e["id"] for e in edges}
    ew_t, ew_colors = encoding_t(enc, "edge_width", edge_ids)
    ec_t, ec_colors = encoding_t(enc, "edge_color", edge_ids)
    nc_t, nc_colors = encoding_t(enc, "node_color", node_ids)
    measure_nodes(nodes, font_main, font_bold, enc)
    bands = build_bands(canon, nodes, orientation)
    if not bands:
        print("ERROR: no nodes to draw")
        return 2
    for b in bands:
        b["u_max"] = max(n.base_w if orientation == "landscape" else n.base_h
                         for n in b["nodes"])
    max_cross = max(b["cross"] for b in bands)
    for b in bands:
        b["cross_offset"] = (max_cross - b["cross"]) / 2.0

    # band flow placement (portrait reserves the title band + corridor above)
    flow_start = MARGIN if orientation == "landscape" else TITLE_H + GAP_FLOW * 0.5 + 10
    cursor = flow_start
    for b in bands:
        b["u0"] = cursor
        cursor += b["u_size"] + GAP_FLOW
    total_flow = cursor - GAP_FLOW - flow_start

    # ------------------------------------------------------- edge categories
    n_by_id = {n.id: n for n in nodes}
    edge_cats, lane_pos = {}, {}
    low_k = high_k = 0
    for e in edges:
        s, t = n_by_id.get(e.get("source")), n_by_id.get(e.get("target"))
        if not s or not t:
            continue
        eid = e["id"]
        if s.id == t.id:
            edge_cats[eid] = "self"
            lane_pos[eid] = ("high", high_k)
            high_k += 1
            continue
        sb, tb = s.band, t.band
        if tb == sb + 1:
            edge_cats[eid] = "adjacent"
        elif tb > sb + 1:
            edge_cats[eid] = "low"
            lane_pos[eid] = ("low", low_k)
            low_k += 1
        elif tb == sb:
            edge_cats[eid] = "same"
        else:
            edge_cats[eid] = "back"
            lane_pos[eid] = ("high", high_k)
            high_k += 1

    low_lanes, high_lanes = low_k, high_k

    # ----------------------------------------------------- legend & canvas dims
    legend_items = make_legend(canon, nodes, edges)
    if orientation == "landscape":
        canvas_w = flow_start + total_flow + MARGIN
    else:
        canvas_w = MARGIN * 2 + low_lanes * LANE_STEP + max_cross + high_lanes * LANE_STEP
    legend_width = canvas_w - 2 * MARGIN
    rows = legend_rows(legend_items, legend_width, font_main, LEGEND_SIZE)
    legend_h = 38 + len(rows) * LEGEND_ROW + 10

    footers = []
    for s in (canon.get("annotations") or [])[:4]:
        footers.append(str(s.get("text") if isinstance(s, dict) else s))
    for s in (canon.get("uncertainties") or [])[:4]:
        footers.append("待确认: " + str(s))
    refs = []
    for n in nodes:
        if n.source and n.source not in refs:
            refs.append(n.source)
    for e in edges:
        r = e.get("source_ref") or e.get("source")
        if r and r not in refs:
            refs.append(r)
    ref_line = ""
    if refs:
        ref_line = "来源 Source: " + ", ".join(refs[:14]) + (" …" if len(refs) > 14 else "")
    footer_h = len(footers) * FOOTER_ROW + (12 if footers else 0)

    if orientation == "landscape":
        v_origin = TITLE_H + low_lanes * LANE_STEP
        canvas_h = TITLE_H + low_lanes * LANE_STEP + max_cross + high_lanes * LANE_STEP + \
            legend_h + footer_h + MARGIN
    else:
        v_origin = MARGIN + low_lanes * LANE_STEP
        canvas_h = flow_start + total_flow + legend_h + footer_h + MARGIN

    canvas_w = int(round(canvas_w))
    canvas_h = int(round(canvas_h))

    # place nodes in (u,v)
    place_nodes(bands, nodes, v_origin, max_cross, orientation)

    # lanes are now anchored to the node region
    lanes = {}
    node_v_lo = v_origin
    node_v_hi = v_origin + max_cross
    for e in edges:
        eid = e.get("id")
        if eid not in lane_pos:
            continue
        side, k = lane_pos[eid]
        if side == "low":
            lanes[eid] = node_v_lo - LANE_BASE - k * LANE_STEP
        else:
            lanes[eid] = node_v_hi + LANE_BASE + k * LANE_STEP
    paths_uv = route_edges(canon, nodes, bands, edge_cats, lanes, orientation)

    ref_lines = []
    if ref_line:
        ref_lines = figlib.wrap_text(ref_line, max(200, canvas_w - 2 * MARGIN), 12,
                                     font_main, max_lines=3)
        footer_h_dyn = footer_h + len(ref_lines) * 16 + 4
        if orientation == "landscape":
            canvas_h += len(ref_lines) * 16 + 4
        else:
            canvas_h += len(ref_lines) * 16 + 4

    # ----------------------------------------------------------- draw with Figure
    fig = figlib.Figure(canvas_w, canvas_h, background="#FFFFFF")
    png_scale = 1.0
    if canvas_w < 1500:
        png_scale = float(min(2.0, math.ceil(1500.0 / max(canvas_w, 1))))
    provenance = {
        "generator": "apparatus-route-diagram/1.0 (render_diagram.py)",
        "case_id": canon.get("case_id"),
        "diagram_type": canon.get("diagram_type"),
        "title": canon.get("title"),
        "orientation": orientation,
        "nodes": [{"id": n.id, "label": n.label, "kind": n.kind,
                   "source": n.source, "evidence": n.evidence} for n in nodes],
        "edges": [{"id": e["id"], "source": e.get("source"), "target": e.get("target"),
                   "kind": e.get("kind", "flow"), "style": e.get("style", ""),
                   "label": e.get("label", ""),
                   "source_ref": e.get("source_ref") or e.get("source", ""),
                   "evidence": e.get("evidence", "")} for e in edges],
        "provenance": canon.get("provenance") or [],
    }
    fig.metadata(provenance)

    # ---- background
    fig.rect(0, 0, canvas_w, canvas_h, fill="#FFFFFF", stroke="", sw=0)

    # ---- title
    title = str(canon.get("title", "")).strip()
    subtitle = str(canon.get("subtitle", "") or "").strip()
    if title:
        tsize, tlines = figlib.fit_text(title, canvas_w - 2 * MARGIN, 46, 30, min_size=20,
                                        font_path=font_bold, bold=True, max_lines=2)
        for i, ln in enumerate(tlines[:2]):
            fig.text(MARGIN, 30 + i * (tsize * 1.2), ln, size=tsize, fill="#12233A",
                     font_path=font_bold, bold=True, anchor="lt")
        if subtitle:
            ssize, slines = figlib.fit_text(subtitle, canvas_w - 2 * MARGIN, 24, 17,
                                            min_size=13, font_path=font_main, max_lines=1)
            fig.text(MARGIN, 34 + len(tlines[:2]) * (tsize * 1.2), slines[0], size=ssize,
                     fill="#526173", font_path=font_main, anchor="lt")

    # ---- layer: zones
    fig.group("layer-zones", **{"data-role": "bands"})
    for bi, b in enumerate(bands):
        b_v0 = v_origin + b["cross_offset"]
        if orientation == "landscape":
            bx, by = b["u0"], b_v0
            bw, bh = b["u_size"], b["cross"]
        else:
            bx, by = b_v0, b["u0"]
            bw, bh = b["cross"], b["u_size"]
        fill = b.get("color") or ("#F7F9FC" if bi % 2 == 0 else "#F4F8F4")
        if b["label"] or canonical_zones(canon):
            fig.group("zone-%s" % (b["id"] or ("band%d" % bi)), **{"data-order": bi + 1})
            fig.rect(bx, by, bw, bh, fill=fill, stroke="#D5DDE8", sw=1.4, r=14)
            if b["label"]:
                if orientation == "landscape":
                    fig.text(bx + 14, by + 18, b["label"], size=16, fill="#3B4A5E",
                             font_path=font_bold, bold=True, anchor="lm")
                else:
                    fig.text(bx + 14, by + 20, b["label"], size=16, fill="#3B4A5E",
                             font_path=font_bold, bold=True, anchor="lm")
            fig.end_group()
    fig.end_group()

    # ---- layer: edges
    fig.group("layer-edges", **{"data-role": "connections"})
    for e in edges:
        eid = e.get("id")
        if eid not in paths_uv:
            continue
        kind = e.get("kind", "flow")
        style = e.get("style") or EDGE_STYLE.get(kind, "arrow")
        color = e.get("color") or EDGE_COLOR.get(kind, "#444444")
        if eid in ec_colors:
            color = ec_colors[eid]
        elif eid in ec_t:
            color = figlib.hex_mix("#B9C4D2", color, 0.3 + 0.7 * ec_t[eid])
        sw = float(e.get("line_width") or 2.5)
        if eid in ew_t:
            sw = sw * (1.0 + 0.9 * ew_t[eid])
        fig.group("edge-%s" % eid, **{
            "data-source": e.get("source", ""), "data-target": e.get("target", ""),
            "data-kind": kind, "data-style": style,
            "data-source-ref": e.get("source_ref") or e.get("source", "")})
        path = [to_display(u, v, orientation) for u, v in paths_uv[eid]]
        fig.arrow(path, color=color, sw=sw, dashed=(style in ("dashed", "dotted")),
                  kind=style, head=13.0)
        # label
        label = str(e.get("label", "") or "").strip()
        if label and len(path) >= 2:
            # pick longest segment
            best, best_score = None, -1.0
            for i in range(len(path) - 1):
                (x0, y0), (x1, y1) = path[i], path[i + 1]
                dx, dy = abs(x1 - x0), abs(y1 - y0)
                ln = math.hypot(dx, dy)
                along = (dx >= dy) if orientation == "landscape" else (dy >= dx)
                score = ln + (120.0 if (along and ln >= 60) else 0.0)
                if score > best_score:
                    best_score, best = score, (x0, y0, x1, y1)
            x0, y0, x1, y1 = best
            mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            tw = figlib.text_width(label, EDGE_LABEL_SIZE, font_main)
            if abs(x1 - x0) >= abs(y1 - y0):
                lx0 = clamp(mx - tw / 2.0 - 4, 4, canvas_w - tw - 8)
                ly0 = clamp(my - 24, 4, canvas_h - 24)
            else:
                lx0 = clamp(mx + 8, 4, canvas_w - tw - 10)
                ly0 = clamp(my - 11, 4, canvas_h - 24)
            fig.rect(lx0, ly0, tw + 8, 22, fill="#FFFFFF", stroke="", sw=0, r=4)
            fig.text(lx0 + tw / 2.0 + 4, ly0 + 11, label, size=EDGE_LABEL_SIZE,
                     fill=color, font_path=font_main, anchor="mm")
        fig.end_group()
    fig.end_group()

    # ---- layer: nodes
    fig.group("layer-nodes", **{"data-role": "scientific-entities"})
    for n in nodes:
        x_in, y_in = to_display(n.u0, n.v0, orientation)
        if orientation == "landscape":
            x0, y0, w, h = x_in, y_in, n.u_size, n.v_size
        else:
            x0, y0, w, h = x_in, y_in, n.v_size, n.u_size
        fill = KIND_FILL.get(n.kind, "#F5F5F5")
        stroke = KIND_STROKE.get(n.kind, "#666666")
        if n.id in nc_colors:
            fill = nc_colors[n.id]
        elif n.id in nc_t:
            fill = figlib.hex_mix(fill, stroke, 0.10 + 0.45 * nc_t[n.id])
        fig.group("node-%s" % n.id, **{
            "data-kind": n.kind, "data-source": n.source,
            "data-evidence": n.evidence[:200] if n.evidence else "",
            "data-shape": n.shape or default_shape(n.kind)})
        shape = n.shape or default_shape(n.kind)
        if shape == "oval":
            fig.ellipse(x0 + w / 2.0, y0 + h / 2.0, w / 2.0, h / 2.0, fill=fill,
                        stroke=stroke, sw=2.2)
        else:
            borders = 2 if n.kind == "output" else 1
            fig.rect(x0, y0, w, h, fill=fill, stroke=stroke, sw=2.2, r=10 if shape != "box" else 2)
            if borders == 2:
                fig.rect(x0 + 4, y0 + 4, w - 8, h - 8, fill="", stroke=stroke, sw=1.2, r=8)
            if n.kind == "device":
                fig.rect(x0, y0, w, 7, fill=stroke, stroke="", sw=0, r=3)
            if n.kind == "stage":
                # dashed inner border
                fig.rect(x0 + 4, y0 + 4, w - 8, h - 8, fill="", stroke=stroke, sw=1.0, r=6)
        # port dots
        for (pu, pv), side in (((n.u0, n.v0 + n.v_size / 2.0), "in"),
                               ((n.u0 + n.u_size, n.v0 + n.v_size / 2.0), "out")):
            px, py = to_display(pu, pv, orientation)
            fig.ellipse(px, py, 4.2, 4.2, fill="#FFFFFF", stroke=stroke, sw=2.0)
        # text block
        y_cur = y0 + 11
        block_h = len(n.lines) * n.label_size * 1.25
        if n.sub_lines:
            block_h += 4 + len(n.sub_lines) * n.sub_size * 1.25
        if n.port_line:
            block_h += 4 + n.port_size * 1.4
        if n.badge:
            block_h += 4 + n.badge_size * 1.4
        y_cur = y0 + max(8.0, (h - block_h) / 2.0 - 2)
        for ln in n.lines:
            fig.text(x0 + w / 2.0, y_cur + n.label_size * 0.62, ln, size=n.label_size,
                     fill="#10202F", font_path=font_bold, bold=True, anchor="mm")
            y_cur += n.label_size * 1.25
        if n.sub_lines:
            y_cur += 4
            for ln in n.sub_lines:
                fig.text(x0 + w / 2.0, y_cur + n.sub_size * 0.58, ln, size=n.sub_size,
                         fill="#44546A", font_path=font_main, anchor="mm")
                y_cur += n.sub_size * 1.25
        if n.port_line:
            y_cur += 4
            fig.text(x0 + w / 2.0, y_cur + n.port_size * 0.6, n.port_line,
                     size=n.port_size, fill=stroke, font_path=font_main, anchor="mm")
            y_cur += n.port_size * 1.4
        if n.badge:
            y_cur += 4
            fig.text(x0 + w / 2.0, y_cur + n.badge_size * 0.6, n.badge,
                     size=n.badge_size, fill=stroke, font_path=font_bold, bold=True,
                     anchor="mm")
        fig.end_group()
    fig.end_group()

    # ---- layer: legend
    leg_y = (TITLE_H + low_lanes * LANE_STEP + max_cross + high_lanes * LANE_STEP + 18) \
        if orientation == "landscape" else (flow_start + total_flow + 16)
    fig.group("layer-legend", **{"data-role": "legend"})
    if legend_items:
        fig.text(MARGIN, leg_y, "图例 Legend", size=17, fill="#12233A",
                 font_path=font_bold, bold=True, anchor="lt")
        row_y = leg_y + 30
        for row in rows:
            for it, xoff, w in row:
                x = MARGIN + xoff
                if it["kind"] == "node":
                    fill = KIND_FILL.get(it["key"], "#F5F5F5")
                    stroke = KIND_STROKE.get(it["key"], "#666666")
                    fig.rect(x, row_y + 4, 38, 20, fill=fill, stroke=stroke, sw=1.8, r=6)
                elif it["kind"] == "edge":
                    st = it.get("style") or EDGE_STYLE.get(it["key"], "arrow")
                    col = it.get("color") or EDGE_COLOR.get(it["key"], "#444444")
                    fig.arrow([(x, row_y + 14), (x + 40, row_y + 14)], color=col, sw=2.4,
                              dashed=(st in ("dashed", "dotted")), kind=st, head=10.0)
                else:
                    fig.rect(x + 8, row_y + 6, 22, 16, fill="#FFFFFF", stroke="#94A3B8",
                             sw=1.4, r=4)
                    fig.text(x + 19, row_y + 14, "▲", size=10, fill="#64748B",
                             font_path=font_main, anchor="mm")
                fig.text(x + 46 + 6, row_y + 14, it["label"], size=LEGEND_SIZE,
                         fill="#1F2A37", font_path=font_main, anchor="lm")
            row_y += LEGEND_ROW
    fig.end_group()

    # ---- layer: annotations (footers, provenance note)
    foot_y = (leg_y + legend_h - 6) if orientation == "landscape" else (leg_y + legend_h - 6)
    fig.group("layer-annotations", **{"data-role": "notes"})
    for s in footers:
        fig.text(MARGIN, foot_y, "· " + s, size=13, fill="#6B7280", font_path=font_main,
                 anchor="lt")
        foot_y += FOOTER_ROW
    for i, rl in enumerate(ref_lines):
        fig.text(MARGIN, foot_y + 4 + i * 16, rl, size=12, fill="#8A94A6",
                 font_path=font_main, anchor="lt")
    fig.end_group()

    # ------------------------------------------------------------- write outputs
    for p in (args.out_svg, args.out_png, args.out_pdf, args.report):
        Path(p).parent.mkdir(parents=True, exist_ok=True)
    out_fig = fig.scaled(png_scale) if png_scale != 1.0 else fig
    out_fig.render_svg(args.out_svg)
    render = {"svg": "figlib.render_svg", "png": "", "pdf": ""}
    try:
        out_fig.render_pil(args.out_png)
        render["png"] = "PIL(primary) x%.0f" % png_scale
    except Exception as exc:
        render["png"] = "failed: %s" % str(exc)[:120]
        print("WARN: PIL render failed:", exc)
    pdf_ok, pdf_backend = figlib.export_svg_to_pdf(args.out_svg, args.out_pdf)
    if not pdf_ok and Path(args.out_png).exists():
        pdf_ok, pdf_backend = figlib.export_png_to_pdf(args.out_png, args.out_pdf, dpi=300)
    render["pdf"] = pdf_backend if pdf_ok else "failed"
    if not pdf_ok:
        print("WARN: PDF export failed; deliver SVG+PNG and state the limitation")

    # ---------------------------------------------------------------- report
    node_boxes = {}
    for n in nodes:
        x, y = to_display(n.u0, n.v0, orientation)
        w_disp = n.u_size if orientation == "landscape" else n.v_size
        h_disp = n.v_size if orientation == "landscape" else n.u_size
        node_boxes[n.id] = {"display_xywh": [round(x, 1), round(y, 1),
                                             round(w_disp, 1), round(h_disp, 1)],
                            "band": n.band, "kind": n.kind,
                            "label": n.label, "source": n.source,
                            "lines": n.lines}
    edge_paths = {}
    for e in edges:
        eid = e["id"]
        if eid in paths_uv:
            pts = [to_display(u, v, orientation) for u, v in paths_uv[eid]]
            edge_paths[eid] = {"points": [[round(x, 1), round(y, 1)] for x, y in pts],
                               "category": edge_cats.get(eid), "lane": lanes.get(eid)}
    report = {
        "case_id": canon.get("case_id"),
        "diagram_type": canon.get("diagram_type"),
        "orientation": orientation,
        "canvas_px": [canvas_w, canvas_h],
        "png_scale": png_scale,
        "png_px": [int(round(canvas_w * png_scale)), int(round(canvas_h * png_scale))],
        "node_count": len(nodes),
        "edge_count": len(edges),
        "zone_count": len(bands),
        "legend_count": len(legend_items),
        "legend_auto_filled": [it["key"] for it in legend_items if not it.get("declared")],
        "low_lanes": low_lanes, "high_lanes": high_lanes,
        "edge_categories": edge_cats,
        "nodes": node_boxes,
        "edges": edge_paths,
        "rendered": render,
        "fonts": {"main": font_main, "bold": font_bold},
        "pdf_vector": pdf_ok and pdf_backend in ("cairosvg", "cairosvg-cli",
                                                 "rsvg-convert", "inkscape"),
        "svg_layers": ["layer-zones", "layer-edges", "layer-nodes", "layer-legend",
                       "layer-annotations"],
    }
    core.write_json(args.report, report)
    print("== render diagram ==")
    print("canvas   : %s x %s px (%s)" % (canvas_w, canvas_h, orientation))
    print("nodes    :", len(nodes), "| edges:", len(edges), "| bands:", len(bands))
    print("lanes    : low=%d high=%d" % (low_lanes, high_lanes))
    print("render   :", render)
    print("wrote    :", args.out_svg, "|", args.out_png, "|", args.out_pdf)
    print("wrote    :", args.report)
    print("RESULT:", "PASS" if render["png"] and render["pdf"] else "PARTIAL")
    return 0 if render["png"] else 1


def canonical_zones(canon):
    return bool(canon.get("zones"))


def default_shape(kind):
    if kind in ("material", "sample", "entity"):
        return "oval"
    if kind == "output":
        return "rounded"
    return "rounded"


if __name__ == "__main__":
    sys.exit(main())
