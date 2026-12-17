#!/usr/bin/env python3
"""draw_relation_figure.py - deterministic layered layout + PNG/SVG renderer.

Usage:
  python3 /skills/weekly-skill/scripts/draw_relation_figure.py \
      --canonical /app/work/canonical.json \
      --out-png /app/output/figure.png \
      --out-svg /app/work/figure.svg \
      --report /app/work/layout_report.json

The layout is computed from the canonical content model (nodes + directed
edges) and the requested orientation.  Nothing from any specific test case is
hard-coded: every label, edge and style comes from canonical.json.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figlib  # noqa: E402

PALETTE = [
    ("#E8F1FB", "#2B6CB0"),
    ("#E9F7EF", "#2F855A"),
    ("#FEF5E7", "#B7791F"),
    ("#F3EAFB", "#6B46C1"),
    ("#E6F6F8", "#0E7490"),
    ("#FDECEC", "#C53030"),
    ("#F7FAFC", "#4A5568"),
]
EDGE_COLOR = "#1F2937"
TEXT_COLOR = "#111827"

STYLE_ALIASES = {
    "activate": "arrow", "activation": "arrow", "promote": "arrow",
    "positive": "arrow", "arrow": "arrow", "directed": "arrow",
    "inhibit": "inhibit", "inhibition": "inhibit", "suppress": "inhibit",
    "suppression": "inhibit", "block": "inhibit", "repress": "inhibit",
    "dashed": "dashed", "indirect": "dashed", "putative": "dashed",
    "both": "both", "bidirectional": "both", "reversible": "both",
    "none": "none", "line": "none", "undirected": "none",
}


def norm_style(e):
    raw = str(e.get("style", "") or "").strip().lower()
    if raw in STYLE_ALIASES:
        return STYLE_ALIASES[raw]
    for key, val in STYLE_ALIASES.items():
        if key in raw:
            return val
    meaning = str(e.get("meaning", "") or "").lower()
    for key, val in (("inhibit", "inhibit"), ("suppress", "inhibit"), ("抑制", "inhibit"),
                     ("阻断", "inhibit"), ("dashed", "dashed"), ("虚线", "dashed"),
                     ("bidirect", "both"), ("双向", "both")):
        if key in meaning:
            return val
    if e.get("bidirectional") is True:
        return "both"
    return "arrow"


# --------------------------------------------------------------------------
# graph utilities
# --------------------------------------------------------------------------


def tarjan_scc(n, adj):
    index = [0]
    idx = [-1] * n
    low = [0] * n
    on = [False] * n
    stack = []
    comps = []

    sys.setrecursionlimit(max(10000, n * 10))

    def strong(v):
        idx[v] = low[v] = index[0]
        index[0] += 1
        stack.append(v)
        on[v] = True
        for w in adj[v]:
            if idx[w] == -1:
                strong(w)
                low[v] = min(low[v], low[w])
            elif on[w]:
                low[v] = min(low[v], idx[w])
        if low[v] == idx[v]:
            comp = []
            while True:
                w = stack.pop()
                on[w] = False
                comp.append(w)
                if w == v:
                    break
            comps.append(comp)

    for v in range(n):
        if idx[v] == -1:
            strong(v)
    return comps


def compute_ranks(nodes, edges):
    n = len(nodes)
    idx = {nd["id"]: i for i, nd in enumerate(nodes)}
    adj = [[] for _ in range(n)]
    for e in edges:
        if e["source"] in idx and e["target"] in idx and e["source"] != e["target"]:
            adj[idx[e["source"]]].append(idx[e["target"]])
    comps = tarjan_scc(n, adj)
    comp_of = {}
    for ci, comp in enumerate(comps):
        for v in comp:
            comp_of[v] = ci
    c_adj = [set() for _ in comps]
    for v in range(n):
        for w in adj[v]:
            if comp_of[v] != comp_of[w]:
                c_adj[comp_of[v]].add(comp_of[w])
    indeg = [0] * len(comps)
    for ci in range(len(comps)):
        for cj in c_adj[ci]:
            indeg[cj] += 1
    topo = []
    stack = [ci for ci in range(len(comps)) if indeg[ci] == 0]
    while stack:
        c = stack.pop()
        topo.append(c)
        for cj in sorted(c_adj[c]):
            indeg[cj] -= 1
            if indeg[cj] == 0:
                stack.append(cj)
    rank_c = [0] * len(comps)
    for c in topo:
        for cj in sorted(c_adj[c]):
            rank_c[cj] = max(rank_c[cj], rank_c[c] + 1)
    ranks = [rank_c[comp_of[v]] for v in range(n)]
    return ranks


def order_ranks(nodes, edges, ranks):
    n = len(nodes)
    idx = {nd["id"]: i for i, nd in enumerate(nodes)}
    max_rank = max(ranks) if ranks else 0
    layers = [[i for i in range(n) if ranks[i] == r] for r in range(max_rank + 1)]
    for layer in layers:
        layer.sort()
    pred = [[] for _ in range(n)]
    succ = [[] for _ in range(n)]
    for e in edges:
        a, b = idx.get(e["source"]), idx.get(e["target"])
        if a is None or b is None or a == b:
            continue
        if ranks[a] == ranks[b]:
            continue
        if ranks[a] < ranks[b]:
            succ[a].append(b)
            pred[b].append(a)
        else:
            succ[b].append(a)
            pred[a].append(b)

    pos = {}
    for r, layer in enumerate(layers):
        for p, v in enumerate(layer):
            pos[v] = p

    def reorder(r, neighbors):
        layer = layers[r]
        if not layer:
            return
        keys = []
        for v in layer:
            ns = [pos[u] for u in neighbors[v] if u in pos and u not in layer]
            keys.append((sum(ns) / len(ns) if ns else pos[v], pos[v], v))
        keys.sort()
        layers[r] = [k[2] for k in keys]
        for p, v in enumerate(layers[r]):
            pos[v] = p

    for _ in range(6):
        for r in range(1, len(layers)):
            reorder(r, pred)
        for r in range(len(layers) - 2, -1, -1):
            reorder(r, succ)
        for r in range(1, len(layers)):
            reorder(r, pred)
    return layers


# --------------------------------------------------------------------------
# geometry
# --------------------------------------------------------------------------


def rect_anchor(cx, cy, w, h, tx, ty):
    dx, dy = tx - cx, ty - cy
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return cx, cy
    sx = (w / 2.0) / abs(dx) if abs(dx) > 1e-9 else float("inf")
    sy = (h / 2.0) / abs(dy) if abs(dy) > 1e-9 else float("inf")
    s = min(sx, sy)
    return cx + dx * s, cy + dy * s


def frac_point(points, frac):
    """point at `frac` of the total polyline length"""
    segs = []
    total = 0.0
    for i in range(len(points) - 1):
        d = math.hypot(points[i + 1][0] - points[i][0], points[i + 1][1] - points[i][1])
        segs.append(d)
        total += d
    if total <= 0:
        return points[0]
    target = total * frac
    acc = 0.0
    for i, d in enumerate(segs):
        if acc + d >= target:
            t = (target - acc) / d if d else 0.0
            return (points[i][0] + (points[i + 1][0] - points[i][0]) * t,
                    points[i][1] + (points[i + 1][1] - points[i][1]) * t)
        acc += d
    return points[-1]


def midpoint(points):
    """point at half of the total polyline length"""
    segs = []
    total = 0.0
    for i in range(len(points) - 1):
        d = math.hypot(points[i + 1][0] - points[i][0], points[i + 1][1] - points[i][1])
        segs.append(d)
        total += d
    if total <= 0:
        return points[0]
    half = total / 2.0
    acc = 0.0
    for i, d in enumerate(segs):
        if acc + d >= half:
            t = (half - acc) / d if d else 0.0
            return (points[i][0] + (points[i + 1][0] - points[i][0]) * t,
                    points[i][1] + (points[i + 1][1] - points[i][1]) * t)
        acc += d
    return points[-1]


# --------------------------------------------------------------------------
# layout
# --------------------------------------------------------------------------


def layout(canonical):
    nodes = canonical["nodes"]
    edges = canonical["edges"]
    orientation = canonical["layout"]["orientation"]
    portrait = orientation == "portrait"
    font_pref = (canonical.get("style") or {}).get("font")

    cjk_labels = any(figlib.has_cjk(str(nd.get("label", ""))) or
                     figlib.has_cjk(str(nd.get("sublabel", ""))) for nd in nodes)
    cjk_all = cjk_labels or any(figlib.has_cjk(str(e.get("label", ""))) for e in edges) or \
        figlib.has_cjk(str(canonical.get("title", ""))) or \
        any(figlib.has_cjk(str(a)) for a in (canonical.get("annotations") or []))
    font_path = figlib.find_font(cjk=cjk_all, preferred=font_pref)
    font_bold = figlib.find_font(cjk=cjk_all, bold=True, preferred=font_pref)
    if not font_path and cjk_all:
        print("WARNING: no CJK-capable font found; CJK glyphs will not render correctly. "
              "Set SCI_FIG_CJK_FONT to a font file or install fonts-noto-cjk.",
              file=sys.stderr)

    n = len(nodes)
    use_hints = bool(canonical["layout"].get("use_hints")) or \
        any(("layer" in nd or "rank" in nd) for nd in nodes)
    if use_hints:
        ranks = []
        for nd in nodes:
            raw = nd.get("layer", nd.get("rank", 0))
            try:
                ranks.append(int(raw))
            except Exception:
                ranks.append(0)
        if ranks:
            lo = min(ranks)
            ranks = [r - lo for r in ranks]
        layers = order_ranks(nodes, [], ranks)
        for layer in layers:
            layer.sort(key=lambda v: (nodes[v].get("order", nodes[v].get("col", 1e9)), v))
    else:
        ranks = compute_ranks(nodes, edges)
        layers = order_ranks(nodes, edges, ranks)
    max_rank = max(ranks) if ranks else 0

    # ---- natural (unscaled) node metrics ----
    NODE_FS = 34
    PAD_X, PAD_Y = 26, 18
    MIN_W, MIN_H = 150, 74
    metrics = []
    for nd in nodes:
        label = str(nd.get("label", ""))
        sub = str(nd.get("sublabel", ""))
        text = label + ("\n" + sub if sub else "")
        size, lines = figlib.fit_text(text, 300, 210, NODE_FS, 19,
                                      font_path if figlib.has_cjk(text) else figlib.find_font(cjk=False, preferred=font_pref),
                                      bold=False, line_spacing=1.25, max_lines=5)
        fpath = font_path if figlib.has_cjk(text) else figlib.find_font(cjk=False, preferred=font_pref)
        w = max(mw for mw in [figlib.text_width(l, size, fpath) for l in lines] or [0]) + 2 * PAD_X
        h = len(lines) * size * 1.25 + 2 * PAD_Y
        metrics.append({"size": size, "lines": lines, "w": max(MIN_W, w),
                        "h": max(MIN_H, h), "font": fpath})

    # ---- natural spacing ----
    MARGIN = 80
    order_gap = 58
    rank_gap = 118
    rank_extents, order_extents = [], []
    for r in range(max_rank + 1):
        layer = layers[r]
        if portrait:
            rank_extents.append(max([metrics[v]["h"] for v in layer] or [0]))
            order_extents.append(sum(metrics[v]["w"] + order_gap for v in layer) - order_gap
                                 if layer else 0)
        else:
            rank_extents.append(max([metrics[v]["w"] for v in layer] or [0]))
            order_extents.append(sum(metrics[v]["h"] + order_gap for v in layer) - order_gap
                                 if layer else 0)
    order_extent = max(order_extents or [0])
    rank_extent = sum(rank_extents) + rank_gap * max(0, max_rank)
    title_text = str(canonical.get("title", "") or "")
    notes = canonical.get("annotations") or []

    # natural canvas (without title/notes)
    if portrait:
        nat_w = 2 * MARGIN + order_extent
        nat_h = 2 * MARGIN + rank_extent
        major = nat_h
    else:
        nat_w = 2 * MARGIN + rank_extent
        nat_h = 2 * MARGIN + order_extent
        major = nat_w
    target = float((canonical["layout"].get("max_dimension_px") or 2400))
    scale = target / max(major, 1.0)
    scale = max(0.42, min(1.75, scale))

    # ---- scale everything ----
    MARGIN *= scale
    order_gap *= scale
    rank_gap *= scale
    for m in metrics:
        m["w"] *= scale
        m["h"] *= scale
        m["size"] = max(12, m["size"] * scale)
    rank_extents = [x * scale for x in rank_extents]
    order_extents = [x * scale for x in order_extents]
    order_extent = max(order_extents or [0])
    rank_extent = sum(rank_extents) + rank_gap * max(0, max_rank)

    title_size = 40 * scale
    title_bold = True
    if portrait:
        canvas_w = 2 * MARGIN + order_extent
    else:
        canvas_w = 2 * MARGIN + rank_extent
    title_lines = []
    title_h = 0.0
    if title_text:
        tf = font_bold or font_path
        title_lines = figlib.wrap_text(title_text, max(canvas_w - 2 * MARGIN, 300 * scale),
                                       title_size, tf, bold=True)
        title_h = len(title_lines) * title_size * 1.25 + 14 * scale
    notes_size = 22 * scale
    notes_lines = []
    for note in notes:
        notes_lines.extend(figlib.wrap_text(str(note), max(canvas_w - 2 * MARGIN, 300 * scale),
                                            notes_size, font_path))
    notes_h = (len(notes_lines) * notes_size * 1.3 + 10 * scale) if notes_lines else 0.0

    # ---- node positions ----
    pos = {}
    # offset for title block
    top = MARGIN + title_h + (12 * scale if title_h else 0)
    cursor = top
    rank_start = {}
    for r in range(max_rank + 1):
        layer = layers[r]
        if portrait:
            h_r = rank_extents[r]
            y = cursor
            total = order_extents[r]
            x = MARGIN + (order_extent - total) / 2.0
            for v in layer:
                m = metrics[v]
                pos[v] = (x, y + (h_r - m["h"]) / 2.0, m["w"], m["h"])
                x += m["w"] + order_gap
            cursor += h_r + rank_gap
        else:
            w_r = rank_extents[r]
            x = cursor
            total = order_extents[r]
            y = top + (order_extent - total) / 2.0
            for v in layer:
                m = metrics[v]
                pos[v] = (x + (w_r - m["w"]) / 2.0, y, m["w"], m["h"])
                y += m["h"] + order_gap
            cursor += w_r + rank_gap
        rank_start[r] = cursor

    content_w = (2 * MARGIN + (order_extent if portrait else rank_extent))
    content_h = top + (rank_extent if portrait else order_extent) + MARGIN
    canvas_w = max(content_w, 880 * scale / 0.9)
    canvas_h = content_h + notes_h + (10 * scale if notes_h else 0)
    # widen portrait canvas for a pleasant aspect ratio; add height for landscape
    if portrait and canvas_w < 0.62 * canvas_h:
        extra = 0.62 * canvas_h - canvas_w
        dx = extra / 2.0
        canvas_w += extra
        for v in pos:
            x, y, w, h = pos[v]
            pos[v] = (x + dx, y, w, h)
    if (not portrait) and canvas_h < 0.60 * canvas_w:
        extra = 0.60 * canvas_w - canvas_h
        # distribute most extra space below the title, before the graph
        dy = extra * 0.55
        for v in pos:
            x, y, w, h = pos[v]
            pos[v] = (x, y + dy, w, h)
        canvas_h += extra
        notes_h += 0  # notes still anchored to bottom

    # edge width/arrow sizes
    edge_sw = max(1.6, 2.4 * scale)
    arrow_head = max(9.0, 13.0 * scale)
    radius = 14 * scale
    idx = {nd["id"]: i for i, nd in enumerate(nodes)}
    by_pair = {}
    for e in edges:
        a, b = idx.get(e["source"]), idx.get(e["target"])
        if a is None or b is None:
            continue
        if a != b:
            by_pair.setdefault((a, b), []).append(e)
    edge_paths = []
    for ei, e in enumerate(edges):
        a, b = idx.get(e["source"]), idx.get(e["target"])
        if a is None or b is None:
            print("WARNING: edge references unknown node:", e.get("source"), e.get("target"),
                  file=sys.stderr)
            continue
        items = by_pair.get((a, b), [])
        multi = len(items) > 1
        style = norm_style(e)
        ax, ay, aw, ah = pos[a]
        bx, by, bw, bh = pos[b]
        acx, acy = ax + aw / 2, ay + ah / 2
        bcx, bcy = bx + bw / 2, by + bh / 2
        ra, rb = ranks[a], ranks[b]
        if a == b:
            if portrait:
                L = 40 * scale
                pts = [(ax + aw, acy - 10 * scale), (ax + aw + L, acy - 10 * scale),
                       (ax + aw + L, acy - 10 * scale - L), (ax + aw, acy - 10 * scale - L)]
            else:
                L = 40 * scale
                pts = [(acx - 10 * scale, ay), (acx - 10 * scale, ay - L),
                       (acx - 10 * scale - L, ay - L), (acx - 10 * scale - L, ay)]
        elif ra == rb:
            if portrait:
                ytop = min(ay, by) - 32 * scale
                pts = [(acx, ay), (acx, ytop), (bcx, ytop), (bcx, by)]
            else:
                xleft = min(ax, bx) - 32 * scale
                pts = [(ax, acy), (xleft, acy), (xleft, bcy), (bx, bcy)]
        elif abs(ra - rb) == 1:
            sx, sy = rect_anchor(acx, acy, aw, ah, bcx, bcy)
            tx, ty = rect_anchor(bcx, bcy, bw, bh, acx, acy)
            pts = [(sx, sy), (tx, ty)]
            if multi or by_pair.get((b, a)):
                # offset antiparallel/double edges so both stay visible
                off = 8 * scale * (1 if (a, b) <= (b, a) else -1)
                if portrait:
                    pts = [(sx + off, sy), (tx + off, ty)]
                else:
                    pts = [(sx, sy + off), (tx, ty + off)]
        else:
            # route through the outer corridor and the gaps between ranks
            down = rb > ra
            if portrait:
                xs = [p[0] for p in pos.values()]
                ys = [p[1] for p in pos.values()]
                left_x = min(xs) - 34 * scale
                right_x = max(xs) + max(p[2] for p in pos.values()) + 34 * scale
                corridor_x = left_x if (acx + bcx) / 2 < canvas_w / 2 else right_x
                y_s = (ay + ah) if down else ay
                y_t = by if down else (by + bh)
                step = 26 * scale * (1 if down else -1)
                pts = [(acx, y_s), (acx, y_s + step), (corridor_x, y_s + step),
                       (corridor_x, y_t - step), (bcx, y_t - step), (bcx, y_t)]
            else:
                ys = [p[1] for p in pos.values()]
                xs = [p[0] for p in pos.values()]
                top_y = min(ys) - 34 * scale
                bot_y = max(ys) + max(p[3] for p in pos.values()) + 34 * scale
                corridor_y = top_y if (acy + bcy) / 2 < canvas_h / 2 else bot_y
                x_s = (ax + aw) if (rb > ra) else ax
                x_t = bx if (rb > ra) else (bx + bw)
                step = 26 * scale * (1 if rb > ra else -1)
                pts = [(x_s, acy), (x_s + step, acy), (x_s + step, corridor_y),
                       (x_t - step, corridor_y), (x_t - step, bcy), (x_t, bcy)]
        edge_paths.append({"index": ei, "a": a, "b": b, "style": style, "points": pts,
                           "label": str(e.get("label", "") or "")})

    return {
        "nodes": nodes, "pos": pos, "metrics": metrics, "layers": layers,
        "ranks": ranks, "edge_paths": edge_paths, "canvas": (int(math.ceil(canvas_w)),
                                                            int(math.ceil(canvas_h))),
        "scale": scale, "portrait": portrait, "font_path": font_path,
        "font_bold": font_bold, "title": title_text, "title_lines": title_lines,
        "title_size": title_size, "title_h": title_h,
        "notes_lines": notes_lines, "notes_size": notes_size, "notes_h": notes_h,
        "margin": MARGIN, "edge_sw": edge_sw, "arrow_head": arrow_head,
        "radius": radius, "order_gap": order_gap, "rank_gap": rank_gap,
        "edges": edges,
    }


def draw(canonical, lay, out_png, out_svg):
    W, H = lay["canvas"]
    fig = figlib.Figure(W, H)
    nodes = lay["nodes"]
    pos = lay["pos"]
    metrics = lay["metrics"]
    scale = lay["scale"]
    font_path = lay["font_path"]
    font_bold = lay["font_bold"]

    # 1) edges
    for ep in lay["edge_paths"]:
        fig.arrow(ep["points"], color=EDGE_COLOR, sw=lay["edge_sw"],
                  dashed=(ep["style"] == "dashed"),
                  kind=("inhibit" if ep["style"] == "inhibit" else
                        ("both" if ep["style"] == "both" else
                         ("none" if ep["style"] == "none" else "arrow"))),
                  head=lay["arrow_head"])

    # 2) nodes
    groups = {}
    for nd in nodes:
        key = nd.get("group") or nd.get("type") or ""
        if key not in groups:
            groups[key] = len(groups)
    for v, nd in enumerate(nodes):
        x, y, w, h = pos[v]
        m = metrics[v]
        fill = nd.get("fill") or nd.get("color")
        stroke = nd.get("stroke") or nd.get("border")
        if not fill or not stroke:
            pf, ps = PALETTE[groups[nd.get("group") or nd.get("type") or ""] % len(PALETTE)]
            fill = fill or pf
            stroke = stroke or ps
        shape = str(nd.get("shape", "roundrect")).lower()
        if shape in ("ellipse", "oval", "circle"):
            fig.ellipse(x + w / 2, y + h / 2, w / 2, h / 2, fill=fill, stroke=stroke,
                        sw=max(1.8, 2.2 * scale))
        elif shape in ("diamond", "rhombus"):
            fig.polygon([(x + w / 2, y), (x + w, y + h / 2), (x + w / 2, y + h),
                         (x, y + h / 2)], fill=fill, stroke=stroke, sw=max(1.8, 2.2 * scale))
        elif shape in ("plain", "none", "text"):
            pass
        elif shape in ("rect", "rectangle", "square"):
            fig.rect(x, y, w, h, fill=fill, stroke=stroke, sw=max(1.8, 2.2 * scale), r=0)
        else:
            fig.rect(x, y, w, h, fill=fill, stroke=stroke, sw=max(1.8, 2.2 * scale),
                     r=lay["radius"])
        text_color = "#FFFFFF" if (fill.startswith("#") and figlib.hex_luma(fill) < 0.45) else TEXT_COLOR
        fig.text(x + w / 2, y + h / 2, m["lines"], size=m["size"], fill=text_color,
                 font_path=m["font"] or font_path, bold=bool(nd.get("bold")))

    # 3) edge labels (placed on the longest free segment, clamped to canvas)
    node_rects = [(x - pad, y - pad, x + w + pad, y + h + pad)
                  for (x, y, w, h) in pos.values() for pad in [3.0]]
    for ep in lay["edge_paths"]:
        if not ep["label"]:
            continue
        size = max(15.0, 23.0 * scale)
        fpath = font_bold if figlib.has_cjk(ep["label"]) else figlib.find_font(cjk=False)
        lines = figlib.wrap_text(ep["label"], 190 * scale, size, fpath)
        tw = max([figlib.text_width(l, size, fpath) for l in lines] or [0])
        th = len(lines) * size * 1.25
        pad = 5 * scale
        # candidate anchors along the polyline; choose the first free one
        pts = ep["points"]
        candidates = []
        for frac in (0.5, 0.35, 0.65, 0.2, 0.8, 0.1, 0.9):
            candidates.append(frac_point(pts, frac))
        best = None
        for (px, py) in candidates:
            x = max(W * 0 - 0, min(max(px, pad + tw / 2 + 2), W - pad - tw / 2 - 2))
            y = min(max(py, pad + th / 2 + 2), H - pad - th / 2 - 2)
            # score = overlap area with node boxes
            overlap = 0.0
            for (nx0, ny0, nx1, ny1) in node_rects:
                ox = max(0.0, min(nx1, x + tw / 2 + pad) - max(nx0, x - tw / 2 - pad))
                oy = max(0.0, min(ny1, y + th / 2 + pad) - max(ny0, y - th / 2 - pad))
                overlap += ox * oy
            if best is None or overlap < best[0]:
                best = (overlap, x, y)
            if overlap == 0:
                break
        _, mx, my = best
        fig.rect(mx - tw / 2 - pad, my - th / 2 - pad, tw + 2 * pad, th + 2 * pad,
                 fill="#FFFFFF", stroke="", sw=0, r=6 * scale)
        fig.text(mx, my, lines, size=size, fill="#1F2937", font_path=fpath)

    # 4) title
    y = lay["margin"] * 0.7
    if lay["title_lines"]:
        tsize = lay["title_size"]
        tf = font_bold or font_path
        fig.text(W / 2, y + (len(lay["title_lines"]) * tsize * 1.25) / 2.0,
                 lay["title_lines"], size=tsize, fill="#0F172A", font_path=tf, bold=True,
                 line_spacing=1.25)
    # 5) notes
    if lay["notes_lines"]:
        nsize = lay["notes_size"]
        nh = len(lay["notes_lines"]) * nsize * 1.3
        fig.text(W / 2, H - lay["margin"] * 0.55 - nh / 2.0, lay["notes_lines"],
                 size=nsize, fill="#374151", font_path=font_path, line_spacing=1.3)

    Path(out_png).parent.mkdir(parents=True, exist_ok=True)
    backend = ""
    try:
        fig.render_pil(out_png)
        backend = "PIL"
    except Exception as exc:
        print("PIL render failed (%s); trying SVG route" % exc, file=sys.stderr)
        fig.render_svg(out_svg)
        ok, backend = figlib.rasterize_svg(out_svg, out_png)
        if not ok:
            raise RuntimeError("No usable raster backend. Install Pillow or librsvg.")
    fig.render_svg(out_svg)
    return {"backend": backend, "width": W, "height": H}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--canonical", default="/app/work/canonical.json")
    ap.add_argument("--out-png", default="/app/output/figure.png")
    ap.add_argument("--out-svg", default="/app/work/figure.svg")
    ap.add_argument("--report", default="/app/work/layout_report.json")
    args = ap.parse_args()

    canonical = figlib.read_json(args.canonical)
    if not canonical:
        print("ERROR: cannot read", args.canonical, file=sys.stderr)
        return 2
    for key in ("layout", "nodes", "edges"):
        if key not in canonical:
            print("ERROR: canonical.json missing key:", key, file=sys.stderr)
            return 2
    if canonical["layout"].get("orientation") not in ("portrait", "landscape"):
        print("ERROR: layout.orientation must be portrait or landscape", file=sys.stderr)
        return 2

    lay = layout(canonical)
    info = draw(canonical, lay, args.out_png, args.out_svg)
    report = {
        "case_id": canonical.get("case_id"),
        "orientation": canonical["layout"]["orientation"],
        "canvas_px": [info["width"], info["height"]],
        "scale": round(lay["scale"], 4),
        "backend": info["backend"],
        "font": lay["font_path"],
        "font_bold": lay["font_bold"],
        "node_count": len(lay["nodes"]),
        "edge_count": len(lay["edge_paths"]),
        "nodes": [],
        "edges": [],
        "edge_labels_drawn": sum(1 for e in lay["edge_paths"] if e["label"]),
        "title_drawn": bool(lay["title_lines"]),
        "annotations_drawn": len(lay["notes_lines"]),
        "layers": [[lay["nodes"][v]["id"] for v in layer] for layer in lay["layers"]],
    }
    for v, nd in enumerate(lay["nodes"]):
        x, y, w, h = lay["pos"][v]
        report["nodes"].append({"id": nd["id"], "label": nd["label"],
                                "bbox": [round(x, 1), round(y, 1), round(w, 1), round(h, 1)],
                                "rank": lay["ranks"][v],
                                "lines": lay["metrics"][v]["lines"],
                                "font_size": round(lay["metrics"][v]["size"], 1)})
    for ep in lay["edge_paths"]:
        report["edges"].append({"source": lay["nodes"][ep["a"]]["id"],
                                "target": lay["nodes"][ep["b"]]["id"],
                                "style": ep["style"], "label": ep["label"],
                                "points": [[round(x, 1), round(y, 1)] for x, y in ep["points"]]})
    figlib.write_json(args.report, report)
    print("rendered", args.out_png, "via", info["backend"],
          "size=%dx%d" % (info["width"], info["height"]),
          "nodes=%d edges=%d" % (report["node_count"], report["edge_count"]))
    print("orientation:", report["orientation"], "| font:", lay["font_path"] or "(default)")
    print("wrote", args.out_svg, "and", args.report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
