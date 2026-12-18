#!/usr/bin/env python3
"""render_diagram.py — canonical.json -> layered editable SVG + PNG + PDF.

Usage:
  python3 render_diagram.py --canonical /app/work/canonical.json \
      --outdir /app/output --prefix figure --input /input \
      --formats svg,png,pdf

The renderer is deterministic: the same canonical model + data files produce
byte-identical SVG (and identical PNG pixels) on repeated runs.  All text is
emitted as editable SVG <text>; every entity is a named <g id="node-...">.
Charts are drawn from the actual CSV data referenced by the canonical model, so
changing the data file and re-running re-draws the chart while keeping the
series -> colour legend mapping fixed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import diagramlib as dl  # noqa: E402

SKILL_VERSION = "source-bound-editable-diagram/1.0.0"
LAYER_ORDER = ["background", "title", "relations", "nodes", "node-labels", "relation-labels",
               "legend", "charts", "chart-labels", "source-notes", "notes"]
MARGIN = 72
SIDE_RESERVE = 72
INTRA_GAP_TB = 40
INTRA_GAP_LR = 26
LAYER_GAP_TB = 132
LAYER_GAP_LR = 168
NODE_MAX_W = 330
NODE_MIN_W = 150


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


# ---------------------------------------------------------------------------
# Layering / ordering
# ---------------------------------------------------------------------------
def compute_layers(entities, relations):
    """Return ({entity_id: layer}, mode). Explicit `layer` on every entity wins;
    otherwise SCC condensation + longest-path layering on the relation graph."""
    ids = [e["id"] for e in entities]
    if entities and all(e.get("layer") is not None for e in entities):
        return {e["id"]: int(e["layer"]) for e in entities}, "explicit"
    idx = {eid: i for i, eid in enumerate(ids)}
    adj = {eid: [] for eid in ids}
    for r in relations:
        s, t = dl.rel_endpoints(r)
        if s in idx and t in idx and s != t:
            adj[s].append(t)

    # Tarjan SCC (iterative)
    index_counter = [0]
    stack = []
    on_stack = set()
    indices = {}
    low = {}
    sccs = []

    for root in ids:
        work = [(root, 0)]
        while work:
            v, pi = work.pop()
            if pi == 0:
                indices[v] = low[v] = index_counter[0]
                index_counter[0] += 1
                stack.append(v)
                on_stack.add(v)
            recurse = False
            neighbors = adj[v]
            for i in range(pi, len(neighbors)):
                w = neighbors[i]
                if w not in indices:
                    work.append((v, i + 1))
                    work.append((w, 0))
                    recurse = True
                    break
                elif w in on_stack:
                    low[v] = min(low[v], indices[w])
            if recurse:
                continue
            if low[v] == indices[v]:
                comp = []
                while True:
                    w = stack.pop()
                    on_stack.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                sccs.append(comp)
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[v])

    comp_of = {}
    for ci, comp in enumerate(sccs):
        for v in comp:
            comp_of[v] = ci
    cadj = {ci: set() for ci in range(len(sccs))}
    indeg = {ci: 0 for ci in range(len(sccs))}
    for u in ids:
        for v in adj[u]:
            cu, cv = comp_of[u], comp_of[v]
            if cu != cv and cv not in cadj[cu]:
                cadj[cu].add(cv)
                indeg[cv] += 1
    from collections import deque
    q = deque([c for c in range(len(sccs)) if indeg[c] == 0])
    topo = []
    while q:
        c = q.popleft()
        topo.append(c)
        for d in sorted(cadj[c]):
            indeg[d] -= 1
            if indeg[d] == 0:
                q.append(d)
    layer_c = {c: 0 for c in range(len(sccs))}
    for c in topo:
        for d in cadj[c]:
            layer_c[d] = max(layer_c[d], layer_c[c] + 1)
    return {eid: layer_c[comp_of[eid]] for eid in ids}, "computed"


def order_layers(entities, relations, layer_map):
    layers = {}
    for e in entities:
        layers.setdefault(layer_map[e["id"]], []).append(e)
    for li in layers:
        layers[li].sort(key=lambda e: (e.get("order") if isinstance(e.get("order"), (int, float)) else 9999, e["id"]))
    layer_ids = sorted(layers)
    preds = {e["id"]: [] for e in entities}
    succs = {e["id"]: [] for e in entities}
    for r in relations:
        s, t = dl.rel_endpoints(r)
        if s in preds and t in succs and s != t:
            preds[t].append(s)
            succs[s].append(t)

    def pos_map():
        p = {}
        for li in layer_ids:
            for i, e in enumerate(layers[li]):
                p[e["id"]] = i
        return p

    for _ in range(3):
        pos = pos_map()
        for li in layer_ids[1:]:
            def key_down(e):
                ps = [pos[x] for x in preds[e["id"]] if x in pos and layer_map.get(x, 0) < li]
                o = e.get("order") if isinstance(e.get("order"), (int, float)) else 9999
                return (sum(ps) / len(ps) if ps else (pos.get(e["id"], 9999) + 0.0), o, e["id"])
            layers[li].sort(key=key_down)
            for i, e in enumerate(layers[li]):
                pos[e["id"]] = i
        for li in reversed(layer_ids[:-1]):
            def key_up(e):
                ss = [pos[x] for x in succs[e["id"]] if x in pos and layer_map.get(x, 0) > li]
                o = e.get("order") if isinstance(e.get("order"), (int, float)) else 9999
                return (sum(ss) / len(ss) if ss else (pos.get(e["id"], 9999) + 0.0), o, e["id"])
            layers[li].sort(key=key_up)
            for i, e in enumerate(layers[li]):
                pos[e["id"]] = i
    return layers, layer_ids


def node_metric(entity, fb, max_w):
    label = str(entity.get("label") or entity.get("id") or "")
    sub = str(entity.get("sublabel") or "")
    size, lines = 24, None
    for size in (24, 22, 20, 18):
        lines = dl.wrap_text(label, fb, size, max_w - 32, weight="bold")
        if len(lines) <= 4:
            break
    if len(lines) > 4:
        lines = lines[:4]
    sub_lines = dl.wrap_text(sub, fb, 16, max_w - 32, italic=True) if sub else []
    if len(sub_lines) > 2:
        sub_lines = sub_lines[:2]
    tw = max([fb.measure(l, size, "bold") for l in lines] + [0.0])
    sw = max([fb.measure(l, 16, italic=True) for l in sub_lines] + [0.0])
    w = clamp(max(tw, sw) + 38, NODE_MIN_W, max_w)
    line_h = size * 1.28
    sub_h = 16 * 1.32
    h = 28 + len(lines) * line_h + (6 + len(sub_lines) * sub_h if sub_lines else 0)
    h = max(76, h)
    return {"w": w, "h": h, "lines": lines, "sub_lines": sub_lines, "size": size,
            "line_h": line_h, "sub_h": sub_h, "tw": tw, "sw": sw}


def layer_color_map(canon):
    palette = (canon.get("layout") or {}).get("palette") or dl.DEFAULT_PALETTE
    palette = [c for c in palette if dl.is_hex(c)] or dl.DEFAULT_PALETTE
    cmap = {}
    for i, g in enumerate(canon.get("groups") or []):
        gid = g.get("id")
        if gid:
            cmap[gid] = g.get("color") if dl.is_hex(g.get("color")) else palette[i % len(palette)]
    comp_colors = {}
    for e in canon.get("entities") or []:
        comp = e.get("compartment")
        if comp and comp not in comp_colors:
            comp_colors[comp] = palette[(len(comp_colors) + len(cmap)) % len(palette)]
    return cmap, comp_colors, palette


# ---------------------------------------------------------------------------
# Schematic layout
# ---------------------------------------------------------------------------
def layout_schematic(canon, fb, W, top):
    entities = [e for e in (canon.get("entities") or []) if e.get("id")]
    relations = canon.get("relations") or []
    if not entities:
        return None
    layout = canon.get("layout") or {}
    direction = (layout.get("direction") or "").upper()
    if direction not in ("TB", "LR"):
        direction = "TB" if (layout.get("orientation") == "portrait") else "LR"
    layer_map, layer_mode = compute_layers(entities, relations)
    layers, layer_ids = order_layers(entities, relations, layer_map)
    area_left = MARGIN + SIDE_RESERVE
    area_right = W - MARGIN - SIDE_RESERVE
    area_w = max(200, area_right - area_left)
    metrics = {}

    if direction == "TB":
        max_n = max(len(layers[li]) for li in layer_ids)
        max_w = clamp((area_w - INTRA_GAP_TB * (max_n - 1)) / max_n, NODE_MIN_W, NODE_MAX_W)
        for li in layer_ids:
            for e in layers[li]:
                metrics[e["id"]] = node_metric(e, fb, max_w)
        layer_w = {li: sum(metrics[e["id"]]["w"] for e in layers[li]) + INTRA_GAP_TB * (len(layers[li]) - 1)
                   for li in layer_ids}
        needed = max(layer_w.values()) + 2 * (MARGIN + SIDE_RESERVE)
        if needed > W:
            return {"needed_w": needed}
        boxes = {}
        layer_bounds = {}
        band_top = top
        for li in layer_ids:
            max_h = max(metrics[e["id"]]["h"] for e in layers[li])
            total_w = layer_w[li]
            x = (W - total_w) / 2.0
            y_center = band_top + max_h / 2.0
            for e in layers[li]:
                m = metrics[e["id"]]
                boxes[e["id"]] = {"x0": x, "y0": y_center - m["h"] / 2.0, "x1": x + m["w"],
                                  "y1": y_center + m["h"] / 2.0, "cx": x + m["w"] / 2.0,
                                  "cy": y_center, "w": m["w"], "h": m["h"], "metric": m}
                x += m["w"] + INTRA_GAP_TB
            layer_bounds[li] = {"top": band_top, "bottom": band_top + max_h}
            band_top += max_h + LAYER_GAP_TB
        return {"direction": "TB", "boxes": boxes, "metrics": metrics, "layers": layers,
                "layer_ids": layer_ids, "layer_bounds": layer_bounds, "layer_map": layer_map,
                "layer_mode": layer_mode, "bottom": band_top - LAYER_GAP_TB,
                "area": {"left": area_left, "right": area_right, "top": top, "bottom": band_top - LAYER_GAP_TB},
                "node_max_w": max_w}
    else:
        max_w = NODE_MAX_W
        for li in layer_ids:
            for e in layers[li]:
                metrics[e["id"]] = node_metric(e, fb, max_w)
        layer_w = {li: max(metrics[e["id"]]["w"] for e in layers[li]) for li in layer_ids}
        layer_h = {li: sum(metrics[e["id"]]["h"] for e in layers[li]) + INTRA_GAP_LR * (len(layers[li]) - 1)
                   for li in layer_ids}
        needed = sum(layer_w.values()) + LAYER_GAP_LR * (len(layer_ids) - 1) + 2 * (MARGIN + SIDE_RESERVE)
        if needed > W:
            return {"needed_w": needed}
        boxes = {}
        layer_bounds = {}
        x_cursor = area_left
        max_h_all = max(layer_h.values())
        for li in layer_ids:
            total_h = layer_h[li]
            y = top + (max_h_all - total_h) / 2.0
            x_center = x_cursor + layer_w[li] / 2.0
            for e in layers[li]:
                m = metrics[e["id"]]
                boxes[e["id"]] = {"x0": x_center - m["w"] / 2.0, "y0": y, "x1": x_center + m["w"] / 2.0,
                                  "y1": y + m["h"], "cx": x_center, "cy": y + m["h"] / 2.0,
                                  "w": m["w"], "h": m["h"], "metric": m}
                y += m["h"] + INTRA_GAP_LR
            layer_bounds[li] = {"left": x_cursor, "right": x_cursor + layer_w[li]}
            x_cursor += layer_w[li] + LAYER_GAP_LR
        return {"direction": "LR", "boxes": boxes, "metrics": metrics, "layers": layers,
                "layer_ids": layer_ids, "layer_bounds": layer_bounds, "layer_map": layer_map,
                "layer_mode": layer_mode, "bottom": top + max_h_all,
                "area": {"left": area_left, "right": area_right, "top": top, "bottom": top + max_h_all},
                "node_max_w": max_w}


# ---------------------------------------------------------------------------
# Drawing: schematic
# ---------------------------------------------------------------------------
def entity_box_color(e, cmap, comp_colors):
    gid = e.get("group")
    if gid and gid in cmap:
        return cmap[gid]
    comp = e.get("compartment")
    if comp and comp in comp_colors:
        return comp_colors[comp]
    if dl.is_hex(e.get("color")):
        return e["color"]
    return "#34495e"


def draw_node(scene, e, box, color, fb):
    gid = "node-" + re.sub(r"[^A-Za-z0-9_\-]", "_", e["id"])
    m = box["metric"]
    fill = e.get("fill") if dl.is_hex(e.get("fill")) else dl.tint(color, 0.88)
    stroke = color if dl.is_hex(color) else "#34495e"
    shape = (e.get("shape") or "box").lower()
    if shape in ("ellipse", "oval"):
        scene.ellipse(box["cx"], box["cy"], box["w"] / 2.0, box["h"] / 2.0,
                      fill=fill, stroke=stroke, sw=2.0, layer="nodes", gid=gid)
    elif shape in ("round", "pill"):
        scene.rect(box["x0"], box["y0"], box["w"], box["h"], fill=fill, stroke=stroke, sw=2.0,
                   rx=box["h"] / 2.0, layer="nodes", gid=gid)
    else:
        scene.rect(box["x0"], box["y0"], box["w"], box["h"], fill=fill, stroke=stroke, sw=2.0,
                   rx=14, layer="nodes", gid=gid)
    lines = m["lines"]
    sub_lines = m["sub_lines"]
    total_h = len(lines) * m["line_h"] + (6 + len(sub_lines) * m["sub_h"] if sub_lines else 0)
    y = box["cy"] - total_h / 2.0
    for line in lines:
        baseline = y + m["size"] * 0.86
        scene.text(box["cx"], baseline, line, size=m["size"], fill=dl.INK, anchor="middle",
                   weight="bold", layer="node-labels", gid=gid, role="entity-label:" + e["id"])
        y += m["line_h"]
    if sub_lines:
        y += 6
        for line in sub_lines:
            baseline = y + 16 * 0.86
            scene.text(box["cx"], baseline, line, size=16, fill=dl.MUTED, anchor="middle",
                       italic=True, layer="node-labels", gid=gid, role="entity-sublabel:" + e["id"])
            y += m["sub_h"]


def _rect_intersects_label(mx, my, tw, th, boxes, pad=4):
    for b in boxes:
        if b["x0"] - pad <= mx <= b["x1"] + pad and b["y0"] - pad <= my <= b["y1"] + pad:
            return True
    return False


def _anchor_point(pts, side, frac=0.5):
    """Point at fraction frac along the polyline (by length)."""
    segs = []
    total = 0.0
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        L = abs(x1 - x0) + abs(y1 - y0)
        segs.append((x0, y0, x1, y1, L))
        total += L
    target = total * frac
    acc = 0.0
    for x0, y0, x1, y1, L in segs:
        if acc + L >= target and L > 0:
            f = (target - acc) / L
            return x0 + (x1 - x0) * f, y0 + (y1 - y0) * f, (x0, y0, x1, y1, L)
        acc += L
    x0, y0, x1, y1, L = segs[-1]
    return x1, y1, (x0, y0, x1, y1, L)


def route_and_draw_edges(scene, canon, geom, W, fb):
    boxes = geom["boxes"]
    layer_map = geom["layer_map"]
    layers = geom["layers"]
    layer_ids = geom["layer_ids"]
    layer_bounds = geom["layer_bounds"]
    direction = geom["direction"]
    area = geom["area"]
    relations = canon.get("relations") or []
    show_labels = (canon.get("layout") or {}).get("show_relation_labels", True)
    counters = {}
    placed_labels = []
    drawn = []
    ext_max_y = geom.get("bottom", 0.0)
    ext_max_x = 0.0

    def next_offset(key, step=13):
        k = counters.get(key, 0)
        counters[key] = k + 1
        return k * step

    for ri, r in enumerate(relations):
        s, t = dl.rel_endpoints(r)
        if s not in boxes or t not in boxes or s == t:
            continue
        sb, tb = boxes[s], boxes[t]
        sl, tl = layer_map.get(s, 0), layer_map.get(t, 0)
        rtype = dl.norm_rel_type(r.get("type") or r.get("relation") or "arrow")
        style = dl.rel_style(rtype)
        color = r.get("color") if dl.is_hex(r.get("color")) else style["color"]
        astyle = style["style"]
        dashed = bool(r.get("dashed")) or astyle == "inhibit"
        if r.get("line") == "dashed":
            dashed = True
        if r.get("line") == "solid" and astyle != "inhibit":
            dashed = False
        arrow_end = astyle in ("arrow", "inhibit", "both")
        arrow_start = astyle == "both"
        end_kind = "inhibit" if astyle == "inhibit" else "arrow"
        gid = "edge-" + re.sub(r"[^A-Za-z0-9_\-]", "_", str(r.get("id") or f"r{ri + 1}"))
        pts = []

        if direction == "TB":
            if tl == sl + 1:
                mid = (layer_bounds[sl]["bottom"] + layer_bounds[tl]["top"]) / 2.0
                pts = [(sb["cx"], sb["y1"]), (sb["cx"], mid), (tb["cx"], mid), (tb["cx"], tb["y0"])]
                end_dir, start_dir = (0, 1), (0, -1)
            elif tl == sl:
                k = next_offset(("same", sl))
                y_corr = layer_bounds[sl]["bottom"] + 24 + k
                pts = [(sb["cx"], sb["y1"]), (sb["cx"], y_corr), (tb["cx"], y_corr), (tb["cx"], tb["y1"])]
                end_dir, start_dir = (0, -1), (0, 1)
            elif tl > sl + 1:
                side_right = (sb["cx"] + tb["cx"]) / 2.0 >= W / 2.0
                key = ("corr", "R" if side_right else "L")
                k = next_offset(key)
                corr = min(W - 16, area["right"] + 26 + k) if side_right else max(16, area["left"] - 26 - k)
                y1 = sb["y1"] + 20
                y2 = tb["y0"] - 20
                if y2 <= y1:
                    y1 = (sb["y1"] + tb["y0"]) / 2.0 - 4
                    y2 = (sb["y1"] + tb["y0"]) / 2.0 + 4
                pts = [(sb["cx"], sb["y1"]), (sb["cx"], y1), (corr, y1), (corr, y2),
                       (tb["cx"], y2), (tb["cx"], tb["y0"])]
                end_dir, start_dir = (0, 1), (0, -1)
            else:  # back edge: outside horizontal corridor
                side_right = sb["cx"] >= tb["cx"]
                key = ("back", "R" if side_right else "L")
                k = next_offset(key)
                corr = min(W - 16, area["right"] + 26 + k) if side_right else max(16, area["left"] - 26 - k)
                sx = sb["x1"] if side_right else sb["x0"]
                ex = tb["x1"] if side_right else tb["x0"]
                pts = [(sx, sb["cy"]), (corr, sb["cy"]), (corr, tb["cy"]), (ex, tb["cy"])]
                end_dir = (-1, 0) if side_right else (1, 0)
                start_dir = (1, 0) if side_right else (-1, 0)
        else:  # LR
            if tl == sl + 1:
                mid = (layer_bounds[sl]["right"] + layer_bounds[tl]["left"]) / 2.0
                pts = [(sb["x1"], sb["cy"]), (mid, sb["cy"]), (mid, tb["cy"]), (tb["x0"], tb["cy"])]
                end_dir, start_dir = (1, 0), (-1, 0)
            elif tl == sl:
                k = next_offset(("same", sl))
                x_corr = layer_bounds[sl]["right"] + 24 + k
                pts = [(sb["x1"], sb["cy"]), (x_corr, sb["cy"]), (x_corr, tb["cy"]), (tb["x1"], tb["cy"])]
                end_dir, start_dir = (-1, 0), (1, 0)
            else:
                use_top = (sb["cy"] + tb["cy"]) / 2.0 <= (area["top"] + area["bottom"]) / 2.0
                key = ("corr", "T" if use_top else "B")
                k = next_offset(key)
                if tl > sl + 1 and use_top:
                    corr = area["top"] - 26 - k
                    pts = [(sb["cx"], sb["y0"]), (sb["cx"], corr), (tb["cx"], corr), (tb["cx"], tb["y0"])]
                    end_dir, start_dir = (0, 1), (0, -1)
                elif tl > sl + 1:
                    corr = area["bottom"] + 26 + k
                    pts = [(sb["cx"], sb["y1"]), (sb["cx"], corr), (tb["cx"], corr), (tb["cx"], tb["y1"])]
                    end_dir, start_dir = (0, -1), (0, 1)
                elif use_top:  # back edge (tl < sl) via top corridor
                    corr = area["top"] - 26 - k
                    pts = [(sb["cx"], sb["y0"]), (sb["cx"], corr), (tb["cx"], corr), (tb["cx"], tb["y0"])]
                    end_dir, start_dir = (0, 1), (0, -1)
                else:
                    corr = area["bottom"] + 26 + k
                    pts = [(sb["cx"], sb["y1"]), (sb["cx"], corr), (tb["cx"], corr), (tb["cx"], tb["y1"])]
                    end_dir, start_dir = (0, -1), (0, 1)

        ext_max_y = max([ext_max_y] + [p[1] for p in pts])
        ext_max_x = max([ext_max_x] + [p[0] for p in pts])
        # trim the end so the line does not poke through the arrowhead / T-bar
        trimmed = [list(p) for p in pts]
        if arrow_end:
            dx, dy = end_dir
            trimmed[-1][0] -= dx * 9
            trimmed[-1][1] -= dy * 9
        if arrow_start:
            dx, dy = start_dir
            trimmed[0][0] -= dx * 9
            trimmed[0][1] -= dy * 9
        scene.line(trimmed, stroke=color, sw=2.6, dash=[9, 6] if dashed else None,
                   layer="relations", gid=gid)
        tip = (pts[-1][0], pts[-1][1])
        if arrow_end:
            if end_kind == "inhibit":
                scene.tbar(tip, end_dir, color=color, sw=3.2, layer="relations", gid=gid)
            else:
                scene.arrowhead(tip, end_dir, color=color, size=15, layer="relations", gid=gid)
        if arrow_start:
            start_tip = (pts[0][0], pts[0][1])
            scene.arrowhead(start_tip, (-start_dir[0], -start_dir[1]), color=color, size=15,
                            layer="relations", gid=gid)

        # edge label
        label = r.get("label")
        if label is None:
            label = style["label"] if r.get("show_label", show_labels) else ""
        label = str(label or "").strip()
        if label and r.get("show_label", show_labels):
            # choose the longest segment and place the label next to its midpoint
            segs = []
            for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
                segs.append((abs(x1 - x0) + abs(y1 - y0), x0, y0, x1, y1))
            segs.sort(key=lambda s: -s[0])
            placed = False
            for L, x0, y0, x1, y1 in segs:
                mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
                tw = fb.measure(label, 16)
                th = 18
                if abs(x1 - x0) >= abs(y1 - y0):  # horizontal: label above/below the line
                    cand = [(mx, my - 7), (mx, my + 17)]
                else:  # vertical: label to the right/left
                    cand = [(mx + tw / 2.0 + 9, my + 5), (mx - tw / 2.0 - 9, my + 5)]
                for cx, cy in cand:
                    if 8 < cx - tw / 2.0 and cx + tw / 2.0 < W - 8 and 8 < cy - th and cy + 6 < scene.height - 4:
                        if not _rect_intersects_label(cx, cy - 7, tw, th, list(boxes.values())):
                            if not any(abs(cx - px) < (tw + ptw) / 2.0 and abs(cy - py) < 22 for px, py, ptw in placed_labels):
                                scene.rect(cx - tw / 2.0 - 5, cy - 17, tw + 10, 22, fill="#ffffff",
                                           layer="relation-labels", gid=gid)
                                scene.text(cx, cy, label, size=16, fill=color, anchor="middle",
                                           weight="bold", layer="relation-labels", gid=gid,
                                           role="edge-label:" + str(r.get("id") or ri + 1))
                                placed_labels.append((cx, cy, tw))
                                placed = True
                                break
                if placed:
                    break
            if not placed:
                mx, my = pts[len(pts) // 2]
                scene.text(clamp(mx, 30, W - 30), clamp(my - 8, 24, scene.height - 10), label, size=16,
                           fill=color, anchor="middle", weight="bold", layer="relation-labels",
                           gid=gid, role="edge-label:" + str(r.get("id") or ri + 1))
        drawn.append({"from": s, "to": t, "id": r.get("id") or f"r{ri + 1}", "type": rtype,
                      "style": astyle, "dashed": dashed, "points": pts,
                      "label": label, "gid": gid})
    return drawn, {"max_y": ext_max_y, "max_x": ext_max_x}


def legend_items(canon, relations):
    items = []
    explicit = canon.get("legend")
    if explicit:
        for item in explicit:
            if not isinstance(item, dict):
                continue
            rtype = dl.norm_rel_type(item.get("type") or item.get("relation") or "other")
            style = dl.rel_style(rtype)
            items.append({
                "label": item.get("label") or style["label"],
                "color": item.get("color") if dl.is_hex(item.get("color")) else style["color"],
                "style": item.get("style") or style["style"],
            })
        return items
    seen = []
    for r in relations:
        rt = dl.norm_rel_type(r.get("type") or r.get("relation") or "other")
        if rt not in seen:
            seen.append(rt)
    for rt in seen:
        st = dl.rel_style(rt)
        items.append({"label": st["label"], "color": st["color"], "style": st["style"]})
    return items


def draw_legend(scene, items, fb, W, y):
    if not items:
        return y
    x = MARGIN + 10
    row_y = y + 26
    base_x = x
    max_x = W - MARGIN - 10
    for it in items:
        tw = fb.measure(it["label"], 17)
        need = 52 + tw + 30
        if x + need > max_x and x > base_x:
            x = base_x
            row_y += 32
        color = it["color"]
        if it["style"] == "inhibit":
            scene.line([(x, row_y - 4), (x + 36, row_y - 4)], stroke=color, sw=2.6, dash=[8, 5], layer="legend")
            scene.line([(x + 36, row_y - 11), (x + 36, row_y + 3)], stroke=color, sw=3.0, layer="legend")
        elif it["style"] == "both":
            scene.line([(x + 4, row_y - 4), (x + 32, row_y - 4)], stroke=color, sw=2.6, layer="legend")
            scene.arrowhead((x, row_y - 4), (-1, 0), color=color, size=10, layer="legend")
            scene.arrowhead((x + 36, row_y - 4), (1, 0), color=color, size=10, layer="legend")
        elif it["style"] == "dashed":
            scene.line([(x, row_y - 4), (x + 36, row_y - 4)], stroke=color, sw=2.6, dash=[7, 5], layer="legend")
        elif it["style"] == "box":
            scene.rect(x, row_y - 13, 22, 18, fill=color, stroke=color, sw=1.2, rx=3, layer="legend")
        else:
            scene.line([(x, row_y - 4), (x + 30, row_y - 4)], stroke=color, sw=2.6, layer="legend")
            scene.arrowhead((x + 36, row_y - 4), (1, 0), color=color, size=10, layer="legend")
        scene.text(x + 46, row_y, it["label"], size=17, fill=dl.INK, layer="legend", role="legend-label")
        x += need
    return row_y + 8


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
def draw_chart(scene, chart, fb, W, top, letter, data_dir):
    left = MARGIN + 6
    right = W - MARGIN - 6
    rows, src_path, err = dl.load_table(chart, data_dir)
    ttl = chart.get("title") or ""
    scene.text(left, top + 34, (f"{letter}  " if letter else "") + ttl, size=23, fill=dl.INK,
               weight="bold", layer="chart-labels", role="chart-title:" + str(chart.get("id") or ""))
    if err or not rows:
        msg = f"Chart data unavailable: {err or 'no rows'}"
        scene.rect(left, top + 52, right - left, 120, fill="#fdf2f2", stroke="#c0392b", sw=1.2, rx=8, layer="charts")
        scene.text(left + 16, top + 96, msg, size=17, fill="#c0392b", layer="chart-labels")
        return top + 190, {"error": msg, "rows": 0, "source": src_path}

    x_col = chart.get("x") or chart.get("x_column") or next(iter(rows[0].keys()))
    series = chart.get("series") or []
    if not series:
        num_cols = []
        for col in rows[0].keys():
            if col == x_col:
                continue
            if any(dl.to_number(r.get(col)) is not None for r in rows):
                num_cols.append(col)
        series = [{"column": c, "label": c} for c in num_cols]
    palette = (chart.get("palette") or (scene.meta.get("palette") or dl.DEFAULT_PALETTE))
    for i, s in enumerate(series):
        s["_color"] = s.get("color") if dl.is_hex(s.get("color")) else palette[i % len(palette)]
        s["_label"] = s.get("label") or s.get("column") or f"series{i + 1}"

    # data extraction
    xs = []
    for r in rows:
        v = r.get(x_col)
        v = "" if v is None else str(v)
        xs.append(v.replace("\n", " ").strip())
    vals = []
    errs = []
    err_map = chart.get("error_columns") or {}
    for s in series:
        col = s.get("column")
        vals.append([dl.to_number(r.get(col)) for r in rows])
        ecol = s.get("error_column") or err_map.get(s.get("_label")) or err_map.get(col)
        errs.append([dl.to_number(r.get(ecol)) if ecol else None for r in rows] if ecol else [None] * len(rows))

    chart_type = (chart.get("chart_type") or chart.get("type") or "bar").lower()
    is_bar = "bar" in chart_type
    allv = [v for lst in vals for v in lst if v is not None]
    if is_bar:
        for lst in vals:
            pass
    if not allv:
        scene.text(left, top + 80, "No numeric values could be parsed for the configured series.",
                   size=17, fill="#c0392b", layer="chart-labels")
        return top + 150, {"error": "no numeric values", "rows": len(rows), "source": src_path}

    ev = [e for lst in errs for e in lst if e is not None]
    vmin, vmax = min(allv), max(allv)
    if is_bar:
        lo = min(0.0, vmin * 1.08 if vmin < 0 else 0.0)
        hi = max(0.0, vmax * 1.15 if vmax > 0 else 0.0)
    else:
        spread = (vmax - vmin) or (abs(vmax) * 0.2 or 1.0)
        lo, hi = vmin - spread * 0.12, vmax + spread * 0.12
    if ev:
        hi = max(hi, (vmax + max(ev)) * 1.08) if is_bar else max(hi, vmax + max(ev) * 1.2)
        lo = min(lo, (vmin - max(ev)) * 1.08) if is_bar else min(lo, vmin - max(ev) * 1.2)
    ticks = dl.nice_ticks(lo, hi, 5)
    ylo, yhi = ticks[0], ticks[-1]
    if yhi == ylo:
        yhi = ylo + 1

    tickw = max(fb.measure(dl.fmt_tick(t), 15) for t in ticks)
    plot_left = left + max(56, tickw + 18)
    plot_right = right
    plot_w = max(120, plot_right - plot_left)

    # legend (series -> colour) — drawn above the y-axis title
    legend_y = top + 64
    lx = plot_left
    legend_rows = 1
    for s in series:
        tw = fb.measure(s["_label"], 15)
        need = 22 + tw + 26
        if lx + need > plot_right and lx > plot_left:
            lx = plot_left
            legend_rows += 1
        yy = legend_y + (legend_rows - 1) * 26
        scene.rect(lx, yy - 12, 15, 15, fill=s["_color"], rx=3, layer="charts")
        scene.text(lx + 21, yy + 1, s["_label"], size=15, fill=dl.INK, layer="chart-labels",
                   role="chart-legend:" + s["_label"])
        lx += need
    plot_top = top + 74 + legend_rows * 24
    y_label = chart.get("y_label") or ""
    y_unit = chart.get("y_unit") or chart.get("unit") or ""
    y_name = f"{y_label}{' (' + y_unit + ')' if y_unit else ''}".strip()
    if y_name:
        scene.text(plot_left, plot_top - 12, y_name, size=17, fill=dl.INK, weight="bold",
                   layer="chart-labels")
    plot_h = 320
    plot_bottom = plot_top + plot_h

    def Y(v):
        return plot_bottom - (v - ylo) / (yhi - ylo) * plot_h

    # grid + y ticks + axes
    for t in ticks:
        yy = Y(t)
        scene.line([(plot_left, yy), (plot_right, yy)], stroke="#e6e6e6", sw=1.0, layer="charts")
        scene.text(plot_left - 10, yy + 5, dl.fmt_tick(t), size=15, fill=dl.MUTED, anchor="end",
                   layer="chart-labels", role="y-tick")
    scene.line([(plot_left, plot_top), (plot_left, plot_bottom)], stroke="#333333", sw=1.6, layer="charts")
    scene.line([(plot_left, plot_bottom), (plot_right, plot_bottom)], stroke="#333333", sw=1.6, layer="charts")

    n = max(1, len(xs))
    slot = plot_w / n
    x_font = 15 if n <= 10 else 13
    x_lines_all = []
    for xv in xs:
        x_lines_all.append(dl.wrap_text(xv, fb, x_font, max(46, slot - 10)))
    max_x_lines = max(len(l) for l in x_lines_all)
    y_zero = Y(min(max(0.0, ylo), yhi))

    if is_bar:
        group_w = slot * 0.74
        nser = max(1, len(series))
        bar_w = min(56.0, group_w / nser)
        group_w = bar_w * nser
        show_values = chart.get("show_values", True)
        for i in range(n):
            gx = plot_left + slot * (i + 0.5) - group_w / 2.0
            for si, s in enumerate(series):
                v = vals[si][i]
                if v is None:
                    continue
                bx = gx + si * bar_w
                yv = Y(v)
                y0, y1 = min(yv, y_zero), max(yv, y_zero)
                scene.rect(bx + 1, y0, max(2, bar_w - 2), max(1, y1 - y0), fill=s["_color"],
                           stroke=s["_color"], sw=1.0, rx=2, layer="charts")
                e = errs[si][i]
                if e is not None and e > 0:
                    e_top, e_bot = Y(v + e), Y(v - e)
                    cx = bx + bar_w / 2.0
                    scene.line([(cx, e_top), (cx, e_bot)], stroke="#333333", sw=1.6, layer="charts")
                    cap = min(8.0, bar_w * 0.32)
                    scene.line([(cx - cap, e_top), (cx + cap, e_top)], stroke="#333333", sw=1.6, layer="charts")
                    scene.line([(cx - cap, e_bot), (cx + cap, e_bot)], stroke="#333333", sw=1.6, layer="charts")
                    top_y = e_top
                else:
                    top_y = yv
                if show_values and bar_w >= 16 and len(xs) * nser <= 46:
                    ty = top_y - 7 if v >= 0 else top_y + 18
                    scene.text(bx + bar_w / 2.0, ty, dl.fmt_tick(v), size=13,
                               fill=dl.MUTED, anchor="middle", layer="chart-labels", role="value-label")
    else:
        show_values = chart.get("show_values", False)
        for si, s in enumerate(series):
            pts = []
            for i in range(n):
                v = vals[si][i]
                cx = plot_left + slot * (i + 0.5)
                if v is None:
                    if len(pts) >= 2:
                        scene.line(pts, stroke=s["_color"], sw=3.0, layer="charts")
                    pts = []
                    continue
                cy = Y(v)
                pts.append((cx, cy))
                e = errs[si][i]
                if e is not None and e > 0:
                    e_top, e_bot = Y(v + e), Y(v - e)
                    scene.line([(cx, e_top), (cx, e_bot)], stroke=s["_color"], sw=1.6, layer="charts")
                    scene.line([(cx - 6, e_top), (cx + 6, e_top)], stroke=s["_color"], sw=1.6, layer="charts")
                    scene.line([(cx - 6, e_bot), (cx + 6, e_bot)], stroke=s["_color"], sw=1.6, layer="charts")
                if show_values:
                    scene.text(cx, Y(v) - 12, dl.fmt_tick(v), size=13, fill=dl.MUTED, anchor="middle",
                               layer="chart-labels", role="value-label")
            if len(pts) >= 2 and "line" in chart_type:
                scene.line(pts, stroke=s["_color"], sw=3.0, layer="charts")
            if "line" in chart_type or "dot" in chart_type or "point" in chart_type:
                for (cx, cy) in pts:
                    scene.ellipse(cx, cy, 5.2, 5.2, fill=s["_color"], stroke="#ffffff", sw=1.5, layer="charts")

    # x tick labels
    for i, lines in enumerate(x_lines_all):
        cx = plot_left + slot * (i + 0.5)
        for j, line in enumerate(lines[:3]):
            scene.text(cx, plot_bottom + 22 + j * 18, line, size=x_font, fill=dl.INK, anchor="middle",
                       layer="chart-labels", role="x-tick")
    x_label = chart.get("x_label") or chart.get("x_title") or ""
    y_cursor = plot_bottom + 22 + min(3, max_x_lines) * 18
    if x_label:
        y_cursor += 28
        scene.text((plot_left + plot_right) / 2.0, y_cursor, x_label, size=17, fill=dl.INK,
                   weight="bold", anchor="middle", layer="chart-labels")
    y_cursor += 30

    # source note
    src_name = chart.get("data_file") or (chart.get("source") or {}).get("file") or "inline data"
    note = f"Data: {src_name} (n = {len(rows)} rows; x = {x_col}; series = {', '.join(s.get('column', '?') for s in series)})"
    quote = (chart.get("source") or {}).get("quote")
    if quote:
        note += f" — \"{str(quote)[:110]}\""
    note_lines = dl.wrap_text(note, fb, 13, plot_w)
    for k, line in enumerate(note_lines):
        scene.text(left, y_cursor + k * 17, line, size=13, fill=dl.MUTED, layer="source-notes",
                   role="data-source")
    bottom = y_cursor + max(0, len(note_lines) - 1) * 17 + 24
    return bottom, {"error": None, "rows": len(rows), "source": src_path, "x": x_col,
                    "series": [{"column": s.get("column"), "label": s["_label"], "color": s["_color"]}
                               for s in series], "chart_type": chart_type,
                    "ticks": ticks, "values": vals, "x_values": xs}


# ---------------------------------------------------------------------------
# Title / notes
# ---------------------------------------------------------------------------
def draw_title(scene, canon, fb, W):
    title = canon.get("title") or ""
    if not title:
        return 48
    lines = dl.wrap_text(title, fb, 34, W - 2 * MARGIN - 60, weight="bold")
    y = 66
    for line in lines[:2]:
        scene.text(W / 2.0, y, line, size=34, fill=dl.INK, anchor="middle", weight="bold",
                   layer="title", role="figure-title")
        y += 44
    return y + 4


def draw_notes(scene, canon, fb, W, y):
    notes = []
    layout = canon.get("layout") or {}
    if layout.get("footer"):
        notes.append(str(layout["footer"]))
    for n in canon.get("notes") or []:
        if isinstance(n, str):
            notes.append(n)
        elif isinstance(n, dict) and n.get("text"):
            notes.append(str(n["text"]))
    if not notes:
        return y
    y += 20
    for note in notes:
        for line in dl.wrap_text(note, fb, 14, W - 2 * MARGIN):
            scene.text(MARGIN, y, line, size=14, fill=dl.MUTED, layer="notes", role="note")
            y += 20
    return y


# ---------------------------------------------------------------------------
# Export helpers
# ---------------------------------------------------------------------------
def export_pdf(svg_text, png_path, pdf_path):
    """SVG -> PDF. Prefer a true vector converter; fall back to a raster PDF via Pillow."""
    attempts = []
    try:
        import cairosvg  # type: ignore
        cairosvg.svg2pdf(bytestring=svg_text.encode("utf-8"), write_to=str(pdf_path))
        return "cairosvg-svg2pdf-vector", attempts
    except Exception as exc:
        attempts.append(f"cairosvg: {type(exc).__name__}")
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        try:
            tmp_svg = pdf_path.with_suffix(".tmp.svg")
            tmp_svg.write_text(svg_text, encoding="utf-8")
            subprocess.run([rsvg, "-f", "pdf", "-o", str(pdf_path), str(tmp_svg)], check=True,
                           timeout=120, capture_output=True)
            tmp_svg.unlink(missing_ok=True)
            if pdf_path.exists() and pdf_path.stat().st_size > 0:
                return "rsvg-convert-vector", attempts
        except Exception as exc:
            attempts.append(f"rsvg-convert: {type(exc).__name__}")
    inkscape = shutil.which("inkscape")
    if inkscape:
        try:
            tmp_svg = pdf_path.with_suffix(".tmp.svg")
            tmp_svg.write_text(svg_text, encoding="utf-8")
            subprocess.run([inkscape, str(tmp_svg), "--export-type=pdf",
                            f"--export-filename={pdf_path}"], check=True, timeout=180, capture_output=True)
            tmp_svg.unlink(missing_ok=True)
            if pdf_path.exists() and pdf_path.stat().st_size > 0:
                return "inkscape-vector", attempts
        except Exception as exc:
            attempts.append(f"inkscape: {type(exc).__name__}")
    # raster fallback: Pillow writes a PDF wrapping the rendered PNG
    if png_path and Path(png_path).exists():
        try:
            from PIL import Image
            img = Image.open(png_path).convert("RGB")
            img.save(pdf_path, "PDF", resolution=300.0)
            if pdf_path.exists() and pdf_path.stat().st_size > 0:
                return "pillow-raster-pdf", attempts
        except Exception as exc:
            attempts.append(f"pillow: {type(exc).__name__}")
    attempts.append("no PDF backend available")
    return None, attempts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--canonical", required=True)
    ap.add_argument("--input", default="/input")
    ap.add_argument("--outdir", default="/app/output")
    ap.add_argument("--work", default=None, help="dir for layout_report.json (default: outdir)")
    ap.add_argument("--prefix", default="figure")
    ap.add_argument("--formats", default="svg,png,pdf")
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--scale", type=int, default=2)
    ap.add_argument("--title", default=None, help="override canonical title")
    ap.add_argument("--no-raster", action="store_true", help="skip PNG/PDF even if Pillow exists")
    args = ap.parse_args()

    canon_path = Path(args.canonical)
    try:
        canon = json.loads(canon_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"ERROR: cannot parse canonical json: {exc}", file=sys.stderr)
        return 2
    if args.title:
        canon["title"] = args.title
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    work = Path(args.work) if args.work else outdir
    work.mkdir(parents=True, exist_ok=True)
    prefix = args.prefix
    formats = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    layout = canon.get("layout") or {}
    orientation = (layout.get("orientation") or "landscape").lower()
    if orientation not in ("landscape", "portrait"):
        orientation = "landscape"

    fb = dl.FontBook()
    W = int(layout.get("width") or (1400 if orientation == "portrait" else 1800))
    W = max(900, W)
    scene = dl.Scene(W, 1200, title=canon.get("title"), font_book=fb)
    scene.layers_order = list(LAYER_ORDER)

    # title geometry (drawn once W is final)
    if canon.get("title"):
        tlines = dl.wrap_text(canon["title"], fb, 34, W - 2 * MARGIN - 60, weight="bold")
        content_top = 66 + len(tlines[:2]) * 44 + 4
    else:
        content_top = 48

    # schematic layout (expand width if needed)
    geom = layout_schematic(canon, fb, W, content_top)
    if geom and geom.get("needed_w"):
        W = int(math.ceil(geom["needed_w"]))
        scene.width = W
        geom = layout_schematic(canon, fb, W, content_top)
        if geom and geom.get("needed_w"):
            return _fail("schematic does not fit in expanded canvas")
    dbg = {}

    # draw title
    draw_title(scene, canon, fb, W)
    cmap, comp_colors, palette = layer_color_map(canon)
    scene.meta.update({"figure_id": canon.get("figure_id"), "orientation": orientation,
                       "palette": palette, "skill": SKILL_VERSION,
                       "canonical_sha256": hashlib.sha256(canon_path.read_bytes()).hexdigest(),
                       "editable": True})

    y = content_top
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    letter_idx = 0
    drawn_edges = []
    if geom:
        # panel letter for the schematic
        sub = str(canon.get("subfigure") or letters[letter_idx])
        scene.text(MARGIN, y + 8, sub, size=30, fill=dl.INK, weight="bold", layer="title",
                   role="panel-letter")
        letter_idx += 1
        # nodes
        for e in canon.get("entities") or []:
            if e.get("id") in geom["boxes"]:
                draw_node(scene, e, geom["boxes"][e["id"]],
                          entity_box_color(e, cmap, comp_colors), fb)
        drawn_edges, _ext = route_and_draw_edges(scene, canon, geom, W, fb)
        y = max(geom["bottom"], float(_ext.get("max_y", geom["bottom"])) + 10)
        # legend
        y = draw_legend(scene, legend_items(canon, canon.get("relations") or []), fb, W, y)
        dbg["schematic"] = {
            "direction": geom["direction"], "layer_mode": geom["layer_mode"],
            "layers": {str(li): [e["id"] for e in geom["layers"][li]] for li in geom["layer_ids"]},
            "nodes": {eid: {k: round(v, 2) if isinstance(v, (int, float)) else v
                            for k, v in b.items() if k != "metric"} for eid, b in geom["boxes"].items()},
            "edges": drawn_edges,
        }

    # charts
    charts = canon.get("charts") or []
    chart_reports = []
    if charts:
        y += 26 if geom else 0
        for ci, chart in enumerate(charts):
            panel = chart.get("panel") or letters[min(letter_idx, len(letters) - 1)]
            if chart.get("panel"):
                letter_idx += 1
            else:
                letter_idx += 1
            bottom, rep = draw_chart(scene, chart, fb, W, y, str(panel), args.input)
            rep["id"] = chart.get("id") or f"chart{ci + 1}"
            rep["panel"] = str(panel)
            chart_reports.append(rep)
            y = bottom + 6
        dbg["charts"] = chart_reports

    y = draw_notes(scene, canon, fb, W, y)
    H = int(math.ceil(y + (54 if not charts and not geom else 36)))
    H = max(H, 420)
    # enforce the requested canvas orientation (the orientation is a hard requirement)
    if orientation == "portrait" and H <= W:
        H = W + 40
    elif orientation == "landscape" and W <= H:
        W = H + 40
        scene.width = W
    scene.height = H

    # background (first layer)
    scene.prims.insert(0, {"t": "rect", "x": 0, "y": 0, "w": scene.width, "h": scene.height,
                           "rx": 0, "fill": "#ffffff", "stroke": None, "sw": 0, "dash": None,
                           "layer": "background"})

    svg_path = outdir / f"{prefix}.svg"
    png_path = outdir / f"{prefix}.png"
    pdf_path = outdir / f"{prefix}.pdf"
    svg_text = scene.to_svg()
    svg_path.write_text(svg_text, encoding="utf-8")

    report = {
        "skill": SKILL_VERSION,
        "canonical": str(canon_path),
        "canonical_sha256": hashlib.sha256(canon_path.read_bytes()).hexdigest(),
        "canvas": [scene.width, scene.height],
        "orientation": orientation,
        "formats": formats,
        "dpi": args.dpi,
        "fonts": {"regular": fb.regular, "bold": fb.bold, "italic": fb.italic, "cjk": fb.cjk,
                  "has_pillow": fb.has_pil},
        "artifacts": {},
        "warnings": [],
        "layout": dbg,
    }

    image = None
    if fb.has_pil:
        try:
            image = scene.to_image(scale=args.scale)
            report["raster"] = {"engine": "pillow", "supersample": args.scale,
                                "text_rendered_as": "raster-on-png (SVG keeps editable text)"}
        except Exception as exc:
            report["warnings"].append(f"rasterization failed: {exc}")
            image = None
    else:
        report["warnings"].append("Pillow not available: PNG/TIFF/PDF previews cannot be rendered")

    if image is not None and "png" in formats:
        image.save(png_path, "PNG", dpi=(args.dpi, args.dpi))
        report["artifacts"]["png"] = {"path": str(png_path), "bytes": png_path.stat().st_size,
                                      "size": [image.width, image.height],
                                      "sha256": hashlib.sha256(png_path.read_bytes()).hexdigest()}
    if image is not None and "tiff" in formats:
        tif_path = outdir / f"{prefix}.tiff"
        image.save(tif_path, "TIFF", dpi=(args.dpi, args.dpi), compression="tiff_lzw")
        report["artifacts"]["tiff"] = {"path": str(tif_path), "bytes": tif_path.stat().st_size}
    if image is not None and "eps" in formats:
        eps_path = outdir / f"{prefix}.eps"
        try:
            image.save(eps_path, "EPS")
            report["artifacts"]["eps"] = {"path": str(eps_path), "bytes": eps_path.stat().st_size,
                                          "note": "raster EPS written by Pillow"}
        except Exception as exc:
            report["warnings"].append(f"EPS export failed: {exc}")

    report["artifacts"]["svg"] = {"path": str(svg_path), "bytes": svg_path.stat().st_size,
                                  "sha256": hashlib.sha256(svg_path.read_bytes()).hexdigest(),
                                  "editable_text_elements": svg_text.count("<text "),
                                  "embedded_images": svg_text.count("<image")}

    if "pdf" in formats:
        method, attempts = None, []
        if not args.no_raster:
            method, attempts = export_pdf(svg_text, png_path if png_path.exists() else None, pdf_path)
        if method:
            report["artifacts"]["pdf"] = {"path": str(pdf_path), "bytes": pdf_path.stat().st_size,
                                          "method": method,
                                          "vector": "vector" in method,
                                          "sha256": hashlib.sha256(pdf_path.read_bytes()).hexdigest()}
            if method == "pillow-raster-pdf":
                report["warnings"].append(
                    "PDF exported via Pillow raster fallback (no vector SVG->PDF converter found); "
                    "text is not selectable in this PDF. Editable SVG is delivered alongside.")
        else:
            report["warnings"].append("PDF export unavailable: no converter and no PNG raster; attempts=" + "; ".join(attempts))
        report["pdf_attempts"] = attempts

    # chart data hash for reproducibility
    for crep in chart_reports:
        if crep.get("source"):
            try:
                crep["data_sha256"] = hashlib.sha256(Path(crep["source"]).read_bytes()).hexdigest()
            except Exception:
                pass

    (work / "layout_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if work != outdir:
        (outdir / "layout_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"RENDER OK: svg={svg_path} canvas={scene.width}x{scene.height} "
          f"entities={len(canon.get('entities') or [])} relations={len(canon.get('relations') or [])} "
          f"charts={len(charts)} png={'yes' if image is not None and 'png' in formats else 'no'} "
          f"pdf={'yes' if 'pdf' in report['artifacts'] else 'no'}")
    for w in report["warnings"]:
        print("WARN:", w)
    return 0


def _fail(msg):
    print("ERROR:", msg, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
