#!/usr/bin/env python3
"""render_mechanism.py - deterministic biological mechanism / pathway diagram renderer.

Usage:
  python3 scripts/render_mechanism.py --canonical /app/work/canonical.json \
      --out-svg /app/output/diagram.svg --out-png /app/output/diagram.png \
      --out-pdf /app/output/diagram.pdf --report /app/work/layout_report.json

Layout (default portrait): compartments are horizontal bands stacked top->bottom
(extracellular -> membrane -> cytoplasm -> nucleus); entities sit left->right in
their compartment in `entities` order; interactions are orthogonal arrows:
same-compartment adjacent = direct, non-adjacent = lane below the band,
adjacent compartments = direct gap connector, multi-compartment = side lanes.
Genes are drawn italic; membrane-spanning entities carry a TM badge; interaction
kind -> arrow/T-bar/both/dashed style; weak/inferred evidence -> dashed/dotted.
Writes layered SVG + PNG (2x when narrow) + PDF (vector if available, else 300dpi).
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import figlib  # noqa: E402

MARGIN = 64
TITLE_H = 104
BAND_HEAD = 30
BAND_PAD = 14
ITEM_GAP = 60
LANE_STEP = 9
SIDE_STEP = 10
LEGEND_ROW = 34
FOOTER_ROW = 18

LABEL_SIZE = 20
SUB_SIZE = 14.5
BADGE_SIZE = 13
EDGE_LABEL_SIZE = 14
LEGEND_SIZE = 15

COMP_COLORS = {
    "extracellular": "#F8FAFC", "extracellular_matrix": "#F7F4EF",
    "membrane": "#FFF7E6", "cytoplasm": "#F1F8F1", "nucleus": "#F3F1FB",
    "organelle": "#FBF2F7", "other": "#F7F9FC",
}
COMP_LABEL = {
    "extracellular": "胞外空间", "extracellular_matrix": "细胞外基质", "membrane": "细胞膜",
    "cytoplasm": "细胞质", "nucleus": "细胞核", "organelle": "细胞器", "other": "其他区室",
}
ENTITY_FILL = {
    "ligand": "#EEF6FF", "receptor": "#E6F1FD", "protein": "#EFF7EE", "gene": "#F3EEFD",
    "complex": "#FDF3E3", "family": "#F5F5F7", "metabolite": "#FDF0E6",
    "cell_type": "#EAF6F6", "organelle": "#FBF0F6", "other": "#F5F5F5",
}
ENTITY_STROKE = {
    "ligand": "#3B82C4", "receptor": "#1D5FA8", "protein": "#4C8A45", "gene": "#7C3AED",
    "complex": "#B4762A", "family": "#64748B", "metabolite": "#B45309",
    "cell_type": "#0F766E", "organelle": "#BE3C8A", "other": "#666666",
}
ENTITY_LABEL = {
    "ligand": "配体", "receptor": "受体", "protein": "蛋白", "gene": "基因",
    "complex": "复合物", "family": "家族", "metabolite": "代谢物", "cell_type": "细胞类型",
    "organelle": "细胞器", "other": "其他实体",
}
EDGE_STYLE = {
    "activation": "arrow", "inhibition": "inhibit", "phosphorylation": "arrow",
    "ubiquitination": "arrow", "binding": "both", "recruitment": "arrow",
    "transport": "arrow", "expression": "dashed", "degradation": "dashed",
    "feedback": "dashed", "other": "arrow",
}
EDGE_COLOR = {
    "activation": "#1F7A3D", "inhibition": "#B91C1C", "phosphorylation": "#1D4ED8",
    "ubiquitination": "#7C3AED", "binding": "#0F766E", "recruitment": "#0E7490",
    "transport": "#B45309", "expression": "#6D28D9", "degradation": "#6B7280",
    "feedback": "#9333EA", "other": "#444444",
}
EDGE_LABEL = {
    "activation": "激活", "inhibition": "抑制（T 形端）", "phosphorylation": "磷酸化（P）",
    "ubiquitination": "泛素化（Ub）", "binding": "结合（双向）", "recruitment": "募集",
    "transport": "转运", "expression": "表达", "degradation": "降解",
    "feedback": "反馈", "other": "其他",
}
EVIDENCE_STYLE = {"weak": "dashed", "inferred": "dotted"}


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def fmt_num(v):
    if isinstance(v, float) and abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    if isinstance(v, float):
        return ("%.3f" % v).rstrip("0").rstrip(".")
    return str(v)


def encoding_scale(enc, channel, ids):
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


class Entity:
    def __init__(self, raw, idx):
        self.raw = raw
        self.idx = idx
        self.id = raw.get("id") or ("e%d" % (idx + 1))
        self.label = str(raw.get("label") or raw.get("name") or "").strip() or self.id
        self.sublabel = str(raw.get("sublabel") or raw.get("description") or "").strip()
        self.etype = raw.get("entity_type", "other")
        self.species = str(raw.get("species", "") or "").strip()
        self.aliases = raw.get("aliases") or []
        self.id_source = str(raw.get("id_source", "") or "").strip()
        self.compartment = raw.get("compartment")
        self.membrane = bool(raw.get("membrane_spanning"))
        self.value = raw.get("value", raw.get("expression"))
        self.unit = raw.get("unit", "")
        self.source = raw.get("source", "")
        self.evidence = raw.get("evidence", "")
        self.lines, self.sub_lines, self.badges = [], [], []
        self.label_size = LABEL_SIZE
        self.base_w = 190.0
        self.base_h = 60.0
        self.u0 = self.v0 = self.u_size = self.v_size = 0.0
        self.band = None

    def badge_lines(self):
        out = []
        if self.species and self.species.lower() not in self.label.lower():
            out.append("物种: %s" % self.species)
        if self.id_source:
            out.append("ID: %s" % self.id_source)
        if self.membrane:
            out.append("跨膜 TM")
        if self.value is not None:
            out.append("值: %s%s" % (fmt_num(self.value),
                                    (" " + str(self.unit)) if self.unit else ""))
        return out[:2]


def measure_entities(ents, font_main, font_bold, font_italic, enc):
    scale, _ = encoding_scale(enc, "node_size", {e.id for e in ents})
    for e in ents:
        bold = e.etype in ("receptor", "complex", "protein")
        fpath = font_italic if e.etype == "gene" else (font_bold if bold else font_main)
        need = figlib.text_width(e.label, LABEL_SIZE, fpath, bold and e.etype != "gene")
        if e.sublabel:
            need = max(need, figlib.text_width(e.sublabel, SUB_SIZE, font_main))
        e.badges = e.badge_lines()
        for b in e.badges:
            need = max(need, figlib.text_width(b, BADGE_SIZE, font_main))
        w = clamp(need + 34, 172, 316)
        inner = w - 26
        size, lines = figlib.fit_text(e.label, inner, 240, LABEL_SIZE, min_size=14,
                                      font_path=fpath,
                                      bold=bold and e.etype != "gene",
                                      line_spacing=1.24, max_lines=5)
        e.label_size = size
        e.label_lines = lines or [e.label]
        e.sub_lines = figlib.wrap_text(e.sublabel, inner, SUB_SIZE, font_main,
                                       max_lines=4) if e.sublabel else []
        h = 22.0 + len(e.label_lines) * size * 1.24
        if e.sub_lines:
            h += 4 + len(e.sub_lines) * SUB_SIZE * 1.24
        if e.badges:
            h += 4 + len(e.badges) * BADGE_SIZE * 1.35
        h = max(h, 58.0)
        f = scale.get(e.id, 1.0)
        e.base_w = w * f
        e.base_h = h * f
        e.font_italic = (e.etype == "gene")
        e.font_bold = bold and e.etype != "gene"
        e.label_size = size * f if f != 1.0 else size
        e.sub_size = SUB_SIZE * f
        e.badge_size = BADGE_SIZE * f
    return scale


def build_bands(canon, ents, orientation):
    comps = canon.get("compartments") or []
    bands = []
    if comps:
        for c in sorted(comps, key=lambda c: c.get("order", 10 ** 6)):
            bands.append({"id": c.get("id"), "label": c.get("label") or COMP_LABEL.get(
                c.get("kind", ""), c.get("id", "")), "kind": c.get("kind", "other"),
                "color": c.get("color", ""), "entities": []})
        by_id = {b["id"]: b for b in bands}
        loose = []
        for e in ents:
            if e.compartment in by_id:
                by_id[e.compartment]["entities"].append(e)
            else:
                loose.append(e)
        if loose:
            bands.append({"id": "__unassigned__", "label": "未分配区室", "kind": "other",
                          "color": "", "entities": loose})
    else:
        bands.append({"id": "__all__", "label": "", "kind": "other", "color": "",
                      "entities": list(ents)})
    bands = [b for b in bands if b["entities"]]
    for bi, b in enumerate(bands):
        for e in b["entities"]:
            e.band = bi
        if orientation == "portrait":
            b["u_extent"] = sum(e.base_w for e in b["entities"]) + \
                ITEM_GAP * (len(b["entities"]) - 1)
            b["cross"] = BAND_HEAD + max(e.base_h for e in b["entities"]) + 2 * BAND_PAD
        else:
            b["u_extent"] = sum(e.base_h for e in b["entities"]) + \
                ITEM_GAP * (len(b["entities"]) - 1)
            b["cross"] = BAND_HEAD + max(e.base_w for e in b["entities"]) + 2 * BAND_PAD
    return bands


def route(canon, ents, bands, orientation, cats, side_lane_start, side_lanes, same_lanes):
    paths = {}
    u_by_id = {e.id: e for e in ents}
    pos = {}
    for b in bands:
        for i, e in enumerate(b["entities"]):
            pos[e.id] = i
    for it in canon.get("interactions") or []:
        iid = it.get("id")
        s, t = u_by_id.get(it.get("source")), u_by_id.get(it.get("target"))
        if not s or not t or iid not in cats:
            continue
        cat = cats[iid]
        s_uc = s.u0 + s.u_size / 2.0
        t_uc = t.u0 + t.u_size / 2.0
        if cat == "inline":
            vc = s.v0 + s.v_size / 2.0
            if t.u0 > s.u0 + 1:
                path = [(s.u0 + s.u_size, vc), (t.u0, vc)]
            else:
                path = [(s.u0, vc), (t.u0 + t.u_size, vc)]
        elif cat == "same_lane":
            lane = same_lanes[iid]
            path = [(s_uc, s.v0 + s.v_size), (s_uc, lane), (t_uc, lane),
                    (t_uc, t.v0 + t.v_size)]
        elif cat == "self":
            lane = same_lanes[iid]
            dx = min(36.0, s.u_size * 0.3)
            path = [(s_uc, s.v0 + s.v_size), (s_uc, lane), (s_uc + dx, lane),
                    (s_uc + dx, s.v0 + s.v_size)]
        elif cat in ("cross_adj", "cross_adj_up"):
            sb, tb = s.band, t.band
            if cat == "cross_adj":
                mid = (bands[sb]["v0"] + bands[sb]["v_size"] + bands[tb]["v0"]) / 2.0
                path = [(s_uc, s.v0 + s.v_size), (s_uc, mid), (t_uc, mid), (t_uc, t.v0)]
            else:
                mid = (bands[tb]["v0"] + bands[tb]["v_size"] + bands[sb]["v0"]) / 2.0
                path = [(s_uc, s.v0), (s_uc, mid), (t_uc, mid), (t_uc, t.v0 + t.v_size)]
        else:  # cross_far / cross_far_up
            sb, tb = s.band, t.band
            lane_u = side_lane_start + side_lanes[iid] * SIDE_STEP
            if cat == "cross_far":
                g_after_s = bands[sb]["v0"] + bands[sb]["v_size"] + 10
                g_before_t = bands[tb]["v0"] - 10
                path = [(s_uc, s.v0 + s.v_size), (s_uc, g_after_s), (lane_u, g_after_s),
                        (lane_u, g_before_t), (t_uc, g_before_t), (t_uc, t.v0)]
            else:
                g_before_s = bands[sb]["v0"] - 10
                g_after_t = bands[tb]["v0"] + bands[tb]["v_size"] + 10
                path = [(s_uc, s.v0), (s_uc, g_before_s), (lane_u, g_before_s),
                        (lane_u, g_after_t), (t_uc, g_after_t),
                        (t_uc, t.v0 + t.v_size)]
        clean = [path[0]]
        for p in path[1:]:
            if abs(p[0] - clean[-1][0]) > 0.01 or abs(p[1] - clean[-1][1]) > 0.01:
                clean.append(p)
        paths[iid] = clean
    return paths


def make_legend(canon, ents, ints, enc):
    items, seen = [], set()
    for item in canon.get("legend") or []:
        key = item.get("key")
        if not key or key in seen:
            continue
        seen.add(key)
        kind = item.get("kind") or ("entity" if key in ENTITY_LABEL else "edge")
        items.append({"key": key, "label": item.get("label") or key, "kind": kind,
                      "style": item.get("style") or "", "color": item.get("color") or "",
                      "declared": True})
    used_types = []
    for e in ents:
        if e.etype not in used_types:
            used_types.append(e.etype)
    for k in used_types:
        if k not in seen:
            seen.add(k)
            items.append({"key": k, "label": ENTITY_LABEL.get(k, k), "kind": "entity",
                          "style": "", "color": "", "declared": False})
    used_kinds = []
    for it in ints:
        if it.get("kind", "other") not in used_kinds:
            used_kinds.append(it.get("kind", "other"))
    for k in used_kinds:
        if k not in seen:
            seen.add(k)
            items.append({"key": k, "label": EDGE_LABEL.get(k, k), "kind": "edge",
                          "style": EDGE_STYLE.get(k, "arrow"), "color": COLOR_OVERRIDE(k),
                          "declared": False})
    used_levels = []
    for it in ints:
        lv = it.get("evidence_level")
        if lv and lv not in used_levels:
            used_levels.append(lv)
    for lv in used_levels:
        key = "evidence:" + lv
        if key in seen:
            continue
        seen.add(key)
        st = EVIDENCE_STYLE.get(lv) or "arrow"
        items.append({"key": key, "label": "证据等级: " + lv, "kind": "edge",
                      "style": st, "color": "#6B7280", "declared": False,
                      "evidence": lv})
    for item in enc:
        mapping = item.get("mapping") or []
        if isinstance(mapping, dict):
            mapping = [{"key": k, "value": v} for k, v in mapping.items()]
        vals = [m.get("value") for m in mapping if isinstance(m.get("value"), (int, float))]
        if not vals:
            continue
        ch = item.get("channel")
        label_txt = "%s: [%s–%s%s]" % (
            item.get("label") or {"node_size": "节点大小", "node_color": "节点颜色",
                                  "edge_width": "连线粗细", "edge_color": "连线颜色"}.get(ch, ch),
            fmt_num(min(vals)), fmt_num(max(vals)),
            (" " + str(item.get("unit"))) if item.get("unit") else "")
        if item.get("meaning"):
            label_txt += "（%s）" % str(item.get("meaning"))
        items.append({"key": "encoding:" + str(ch), "kind": "encoding",
                      "label": label_txt, "style": "", "color": "", "declared": False})
    return items


def COLOR_OVERRIDE(kind):
    return EDGE_COLOR.get(kind, "#444444")


def legend_rows(items, width, font, size):
    rows, row, x = [], [], 0.0
    for it in items:
        tw = figlib.text_width(it["label"], size, font)
        w = 46 + 8 + tw + 26
        if row and x + w > width:
            rows.append(row)
            row, x = [], 0.0
        row.append((it, x, w))
        x += w
    if row:
        rows.append(row)
    return rows


def eff_style(it):
    if it.get("style"):
        return it["style"]
    lv = it.get("evidence_level")
    if lv in EVIDENCE_STYLE:
        return EVIDENCE_STYLE[lv]
    return EDGE_STYLE.get(it.get("kind", "other"), "arrow")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--canonical", default="/app/work/canonical.json")
    ap.add_argument("--out-svg", default="/app/output/diagram.svg")
    ap.add_argument("--out-png", default="/app/output/diagram.png")
    ap.add_argument("--out-pdf", default="/app/output/diagram.pdf")
    ap.add_argument("--report", default="/app/work/layout_report.json")
    args = ap.parse_args()

    canon = core.read_json(args.canonical, None)
    if not canon:
        print("ERROR: cannot read canonical:", args.canonical)
        return 2
    orientation = (canon.get("layout") or {}).get("orientation", "portrait")
    if orientation not in ("portrait", "landscape"):
        orientation = "portrait"
    ents_raw = canon.get("entities") or []
    ints = canon.get("interactions") or []
    enc = canon.get("data_encoding") or []

    font_main = figlib.find_font(cjk=True) or figlib.find_font(cjk=False) or ""
    font_bold = figlib.find_font(cjk=True, bold=True) or font_main
    font_italic = figlib.italic_font(font_main)
    if not font_main:
        print("WARN: no usable font found; labels may fall back to Pillow default")

    ents = [Entity(r, i) for i, r in enumerate(ents_raw)]
    for i, it in enumerate(ints):
        it["_ord"] = i
        if not it.get("id"):
            it["id"] = "i%d" % (i + 1)
    measure_entities(ents, font_main, font_bold, font_italic, enc)
    bands = build_bands(canon, ents, orientation)
    if not bands:
        print("ERROR: no entities to draw")
        return 2

    # ---- classify interactions
    e_by_id = {e.id: e for e in ents}
    pos = {}
    for b in bands:
        for i, e in enumerate(b["entities"]):
            pos[e.id] = i
    cats, same_lane_idx, side_lane_idx = {}, {}, {}
    same_count = [0] * len(bands)
    side_count = 0
    for it in ints:
        iid = it["id"]
        s, t = e_by_id.get(it.get("source")), e_by_id.get(it.get("target"))
        if not s or not t:
            continue
        if s.id == t.id:
            cats[iid] = "self"
            same_lane_idx[iid] = same_count[s.band]
            same_count[s.band] += 1
            continue
        if s.band == t.band:
            if abs(pos.get(s.id, 0) - pos.get(t.id, 0)) == 1:
                cats[iid] = "inline"
            else:
                cats[iid] = "same_lane"
                same_lane_idx[iid] = same_count[s.band]
                same_count[s.band] += 1
        else:
            d = t.band - s.band
            if d == 1:
                cats[iid] = "cross_adj"
            elif d == -1:
                cats[iid] = "cross_adj_up"
            elif d > 1:
                cats[iid] = "cross_far"
                side_lane_idx[iid] = side_count
                side_count += 1
            else:
                cats[iid] = "cross_far_up"
                side_lane_idx[iid] = side_count
                side_count += 1

    # ---- geometry
    u_items_max = max(b["u_extent"] for b in bands)
    u_start = MARGIN if orientation == "portrait" else TITLE_H + 22
    v_start = TITLE_H + 22 if orientation == "portrait" else MARGIN
    u_lane_start = u_start + u_items_max + 18
    u_total = u_lane_start + max(side_count, 0) * SIDE_STEP + 10
    gaps = [34 + 10 * n for n in same_count]
    v_end = v_start
    for bi, b in enumerate(bands):
        b["v0"] = v_end
        b["v_size"] = b["cross"]
        v_end += b["cross"] + gaps[bi]

    if orientation == "portrait":
        canvas_w = u_total + MARGIN
        legend_x0 = MARGIN
    else:
        canvas_w = v_end + MARGIN
        legend_x0 = MARGIN
    legend_items = make_legend(canon, ents, ints, enc)
    rows = legend_rows(legend_items, canvas_w - 2 * MARGIN, font_main, LEGEND_SIZE)
    legend_h = 38 + len(rows) * LEGEND_ROW + 10
    footers = []
    for s in (canon.get("annotations") or [])[:4]:
        footers.append(str(s.get("text") if isinstance(s, dict) else s))
    for s in (canon.get("uncertainties") or [])[:4]:
        footers.append("待确认: " + str(s))
    refs = []
    for e in ents:
        if e.source and e.source not in refs:
            refs.append(e.source)
    for it in ints:
        r = it.get("source_ref") or it.get("source")
        if r and r not in refs:
            refs.append(r)
    footer_h = len(footers) * FOOTER_ROW + (12 if footers else 0)
    ref_line = ""
    if refs:
        ref_line = "来源 Source: " + ", ".join(refs[:14]) + (" …" if len(refs) > 14 else "")
        ref_lines = figlib.wrap_text(ref_line, max(200, canvas_w - 2 * MARGIN), 12,
                                     font_main, max_lines=3)
        footer_h += len(ref_lines) * 16 + 4
    else:
        ref_lines = []
    legend_y = (v_end + 14) if orientation == "portrait" else (u_total + 14)
    canvas_h = int(round(legend_y + legend_h + footer_h + MARGIN))

    # place entities
    for b in bands:
        b["u0"] = u_start + (u_items_max - b["u_extent"]) / 2.0
        cursor = b["u0"]
        for e in b["entities"]:
            if orientation == "portrait":
                e.u_size, e.v_size = e.base_w, e.base_h
            else:
                e.u_size, e.v_size = e.base_h, e.base_w
            max_cross = b["cross"] - BAND_HEAD - 2 * BAND_PAD
            e.u0 = cursor
            e.v0 = b["v0"] + BAND_HEAD + BAND_PAD + (max_cross - e.v_size) / 2.0
            cursor += e.u_size + ITEM_GAP

    same_lanes = {}
    for iid, k in same_lane_idx.items():
        b = bands[e_by_id[ints[[x["id"] for x in ints].index(iid)]["source"]].band]
        same_lanes[iid] = b["v0"] + b["v_size"] + 10 + k * LANE_STEP
    paths_uv = route(canon, ents, bands, orientation, cats, u_lane_start, side_lane_idx,
                     same_lanes)

    # ------------------------------------------------------------- draw
    def disp(u, v):
        return (u, v) if orientation == "portrait" else (v, u)

    fig = figlib.Figure(int(round(canvas_w)), canvas_h, background="#FFFFFF")
    png_scale = 1.0
    if canvas_w < 1500:
        png_scale = float(min(2.0, math.ceil(1500.0 / max(canvas_w, 1))))
    provenance = {
        "generator": "mechanism-pathway-diagram/1.0 (render_mechanism.py)",
        "case_id": canon.get("case_id"),
        "title": canon.get("title"),
        "orientation": orientation,
        "compartments": [{"id": b["id"], "label": b["label"], "kind": b["kind"]}
                         for b in bands],
        "entities": [{"id": e.id, "label": e.label, "entity_type": e.etype,
                      "compartment": e.compartment, "species": e.species,
                      "membrane_spanning": e.membrane, "source": e.source,
                      "evidence": e.evidence} for e in ents],
        "interactions": [{"id": it["id"], "source": it.get("source"),
                          "target": it.get("target"), "kind": it.get("kind", "other"),
                          "style": eff_style(it),
                          "evidence_level": it.get("evidence_level"),
                          "label": it.get("label", ""),
                          "source_ref": it.get("source_ref") or it.get("source", ""),
                          "evidence": it.get("evidence", "")} for it in ints],
        "provenance": canon.get("provenance") or [],
    }
    fig.metadata(provenance)
    fig.rect(0, 0, canvas_w, canvas_h, fill="#FFFFFF", stroke="", sw=0)

    # title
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

    # layer: compartments
    fig.group("layer-compartments", **{"data-role": "compartments"})
    for bi, b in enumerate(bands):
        if orientation == "portrait":
            bx, by = u_start - 24, b["v0"]
            bw, bh = u_items_max + 48, b["v_size"]
        else:
            bx, by = b["v0"], u_start - 24
            bw, bh = b["v_size"], u_items_max + 48
        fill = b.get("color") or COMP_COLORS.get(b["kind"], "#F7F9FC")
        fig.group("compartment-%s" % (b["id"] or ("band%d" % bi)),
                  **{"data-kind": b["kind"], "data-order": bi + 1})
        if b["kind"] == "membrane":
            # dashed band + bilayer hint
            fig.rect(bx, by, bw, bh, fill=fill, stroke="#E0C98A", sw=1.2, r=12)
            if orientation == "portrait":
                for yy in (by + 7, by + bh - 7):
                    fig.polyline([(bx + 12, yy), (bx + bw - 12, yy)], stroke="#D9B45C",
                                 sw=1.2, dashed=True)
            else:
                for xx in (bx + 7, bx + bw - 7):
                    fig.polyline([(xx, by + 12), (xx, by + bh - 12)], stroke="#D9B45C",
                                 sw=1.2, dashed=True)
        else:
            fig.rect(bx, by, bw, bh, fill=fill, stroke="#D5DDE8", sw=1.3, r=12)
        if b["label"]:
            if orientation == "portrait":
                fig.text(bx + 14, by + 16, b["label"], size=15.5, fill="#3B4A5E",
                         font_path=font_bold, bold=True, anchor="lm")
            else:
                fig.text(bx + 12, by + 16, b["label"], size=15.5, fill="#3B4A5E",
                         font_path=font_bold, bold=True, anchor="lm")
        fig.end_group()
    fig.end_group()

    # layer: interactions
    fig.group("layer-interactions", **{"data-role": "interactions"})
    for it in ints:
        iid = it.get("id")
        if iid not in paths_uv:
            continue
        kind = it.get("kind", "other")
        style = eff_style(it)
        color = it.get("color") or EDGE_COLOR.get(kind, "#444444")
        sw = float(it.get("line_width") or 2.5)
        fig.group("interaction-%s" % iid, **{
            "data-source": it.get("source", ""), "data-target": it.get("target", ""),
            "data-kind": kind, "data-style": style,
            "data-evidence-level": it.get("evidence_level") or "",
            "data-source-ref": it.get("source_ref") or it.get("source", "")})
        path = [disp(u, v) for u, v in paths_uv[iid]]
        fig.arrow(path, color=color, sw=sw, dashed=(style in ("dashed", "dotted")),
                  kind=style, head=12.0)
        # modification badges (P / Ub) near the target end of the last segment
        if kind in ("phosphorylation", "ubiquitination") and len(path) >= 2:
            (x0, y0), (x1, y1) = path[-2], path[-1]
            seg = math.hypot(x1 - x0, y1 - y0)
            if seg > 24:
                t = max(0.0, 1.0 - 20.0 / seg)
                cx, cy = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                fig.ellipse(cx, cy, 9.5, 9.5, fill="#FFFFFF", stroke=color, sw=1.8)
                fig.text(cx, cy + 0.5, "P" if kind == "phosphorylation" else "Ub",
                         size=10 if kind == "phosphorylation" else 9, fill=color,
                         font_path=font_bold, bold=True, anchor="mm")
        label = str(it.get("label", "") or "").strip()
        if label and len(path) >= 2:
            best, best_score = None, -1.0
            for i in range(len(path) - 1):
                (x0, y0), (x1, y1) = path[i], path[i + 1]
                dx, dy = abs(x1 - x0), abs(y1 - y0)
                ln = math.hypot(dx, dy)
                along = (dy >= dx) if orientation == "landscape" else (dx >= dy)
                score = ln + (120.0 if (along and ln >= 60) else 0.0)
                if score > best_score:
                    best_score, best = score, (x0, y0, x1, y1)
            x0, y0, x1, y1 = best
            mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            seg_len = math.hypot(x1 - x0, y1 - y0)
            avail = max(20.0, seg_len - 10.0)
            fs = float(EDGE_LABEL_SIZE)
            tw = figlib.text_width(label, fs, font_main)
            if tw > avail:
                fs = max(9.0, fs * avail / max(tw, 1.0))
                tw = figlib.text_width(label, fs, font_main)
            if tw <= avail:
                if abs(x1 - x0) >= abs(y1 - y0):
                    lx0 = clamp(mx - tw / 2.0 - 4, 4, canvas_w - tw - 8)
                    ly0 = clamp(my - fs - 10, 4, canvas_h - fs - 12)
                else:
                    lx0 = clamp(mx + 8, 4, canvas_w - tw - 10)
                    ly0 = clamp(my - fs / 2.0 - 4, 4, canvas_h - fs - 12)
                fig.rect(lx0, ly0, tw + 8, fs + 8, fill="#FFFFFF", stroke="", sw=0, r=4)
                fig.text(lx0 + tw / 2.0 + 4, ly0 + fs / 2.0 + 4, label, size=fs,
                         fill=color, font_path=font_main, anchor="mm")
        fig.end_group()
    fig.end_group()

    # layer: entities
    fig.group("layer-entities", **{"data-role": "entities"})
    nc_t, nc_colors = encoding_scale(enc, "node_color", {e.id for e in ents})
    for e in ents:
        x, y = disp(e.u0, e.v0)
        if orientation == "portrait":
            x0, y0, w, h = x, y, e.u_size, e.v_size
        else:
            x0, y0, w, h = x, y, e.v_size, e.u_size
        fill = ENTITY_FILL.get(e.etype, "#F5F5F5")
        stroke = ENTITY_STROKE.get(e.etype, "#666666")
        if e.id in nc_colors:
            fill = nc_colors[e.id]
        elif e.id in nc_t:
            fill = figlib.hex_mix(fill, stroke, 0.10 + 0.45 * nc_t[e.id])
        fig.group("entity-%s" % e.id, **{
            "data-entity-type": e.etype, "data-compartment": e.compartment or "",
            "data-source": e.source,
            "data-evidence": (e.evidence or "")[:200],
            "data-species": e.species, "data-membrane-spanning": str(e.membrane).lower()})
        if e.etype in ("metabolite", "cell_type", "organelle"):
            fig.ellipse(x0 + w / 2.0, y0 + h / 2.0, w / 2.0, h / 2.0, fill=fill,
                        stroke=stroke, sw=2.2)
        elif e.etype == "family":
            # dashed rectangle outline
            pts = [(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h), (x0, y0)]
            fig.rect(x0, y0, w, h, fill=fill, stroke="", sw=0)
            fig.polyline(pts, stroke=stroke, sw=2.0, dashed=True)
        else:
            fig.rect(x0, y0, w, h, fill=fill, stroke=stroke,
                     sw=3.0 if e.etype == "receptor" else 2.2, r=10)
            if e.etype == "complex":
                fig.rect(x0 + 4, y0 + 4, w - 8, h - 8, fill="", stroke=stroke, sw=1.2, r=7)
            if e.etype == "ligand":
                fig.rect(x0, y0, w, 6, fill=stroke, stroke="", sw=0, r=3)
            if e.etype == "receptor" and e.membrane:
                # transmembrane motif: two short bars on both sides
                for side in (0.25, 0.75):
                    xx = x0 + w * side
                    fig.polyline([(xx, y0 - 5), (xx, y0 + 3)], stroke=stroke, sw=3.0)
                    fig.polyline([(xx, y0 + h - 3), (xx, y0 + h + 5)], stroke=stroke, sw=3.0)
        # text block
        block_h = len(e.label_lines) * e.label_size * 1.24
        if e.sub_lines:
            block_h += 4 + len(e.sub_lines) * e.sub_size * 1.24
        if e.badges:
            block_h += 4 + len(e.badges) * e.badge_size * 1.35
        y_cur = y0 + max(7.0, (h - block_h) / 2.0 - 2)
        for ln in e.label_lines:
            fig.text(x0 + w / 2.0, y_cur + e.label_size * 0.62, ln, size=e.label_size,
                     fill="#10202F", font_path=font_italic if e.font_italic else
                     (font_bold if e.font_bold else font_main),
                     bold=e.font_bold, anchor="mm", italic=e.font_italic)
            y_cur += e.label_size * 1.24
        if e.sub_lines:
            y_cur += 4
            for ln in e.sub_lines:
                fig.text(x0 + w / 2.0, y_cur + e.sub_size * 0.58, ln, size=e.sub_size,
                         fill="#44546A", font_path=font_main, anchor="mm")
                y_cur += e.sub_size * 1.24
        if e.badges:
            y_cur += 4
            for b in e.badges:
                fig.text(x0 + w / 2.0, y_cur + e.badge_size * 0.62, b,
                         size=e.badge_size, fill=stroke, font_path=font_main, anchor="mm")
                y_cur += e.badge_size * 1.35
        fig.end_group()
    fig.end_group()

    # layer: legend
    fig.group("layer-legend", **{"data-role": "legend"})
    if legend_items:
        fig.text(legend_x0, legend_y, "图例 Legend", size=17, fill="#12233A",
                 font_path=font_bold, bold=True, anchor="lt")
        row_y = legend_y + 30
        for row in rows:
            for it, xoff, w in row:
                x = legend_x0 + xoff
                if it["kind"] == "entity":
                    etype = it["key"]
                    fill = ENTITY_FILL.get(etype, "#F5F5F5")
                    stroke = ENTITY_STROKE.get(etype, "#666666")
                    if etype in ("metabolite", "cell_type", "organelle"):
                        fig.ellipse(x + 19, row_y + 14, 19, 10, fill=fill, stroke=stroke, sw=1.8)
                    elif etype == "family":
                        fig.rect(x, row_y + 4, 38, 20, fill=fill, stroke="", sw=0)
                        fig.polyline([(x, row_y + 4), (x + 38, row_y + 4), (x + 38, row_y + 24),
                                      (x, row_y + 24), (x, row_y + 4)], stroke=stroke, sw=1.6,
                                     dashed=True)
                    elif etype == "gene":
                        fig.rect(x, row_y + 4, 38, 20, fill=fill, stroke=stroke, sw=1.8, r=6)
                        fig.text(x + 19, row_y + 14, "A", size=12, fill=stroke,
                                 font_path=font_italic, anchor="mm", italic=True)
                    elif etype == "complex":
                        fig.rect(x, row_y + 4, 38, 20, fill=fill, stroke=stroke, sw=2.0, r=6)
                        fig.rect(x + 3, row_y + 7, 32, 14, fill="", stroke=stroke, sw=1.0, r=4)
                    else:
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
                fig.text(x + 52, row_y + 14, it["label"], size=LEGEND_SIZE,
                         fill="#1F2A37", font_path=font_main, anchor="lm")
            row_y += LEGEND_ROW
    fig.end_group()

    # layer: annotations
    fig.group("layer-annotations", **{"data-role": "notes"})
    foot_y = legend_y + legend_h - 6
    for s in footers:
        fig.text(MARGIN, foot_y, "· " + s, size=13, fill="#6B7280", font_path=font_main,
                 anchor="lt")
        foot_y += FOOTER_ROW
    for i, rl in enumerate(ref_lines):
        fig.text(MARGIN, foot_y + 4 + i * 16, rl, size=12, fill="#8A94A6",
                 font_path=font_main, anchor="lt")
    fig.end_group()

    # ---- write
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

    # ---- report
    ent_boxes = {}
    for e in ents:
        x, y = disp(e.u0, e.v0)
        w, h = (e.u_size, e.v_size) if orientation == "portrait" else (e.v_size, e.u_size)
        ent_boxes[e.id] = {"display_xywh": [round(x, 1), round(y, 1), round(w, 1), round(h, 1)],
                           "band": e.band, "entity_type": e.etype, "label": e.label,
                           "compartment": e.compartment, "source": e.source,
                           "lines": e.label_lines}
    paths = {}
    for it in ints:
        iid = it.get("id")
        if iid in paths_uv:
            paths[iid] = {"points": [[round(x, 1), round(y, 1)] for x, y in
                                     (disp(u, v) for u, v in paths_uv[iid])],
                          "category": cats.get(iid), "kind": it.get("kind"),
                          "style": eff_style(it), "evidence_level": it.get("evidence_level")}
    report = {
        "case_id": canon.get("case_id"),
        "diagram_type": "mechanism",
        "orientation": orientation,
        "canvas_px": [int(round(canvas_w)), canvas_h],
        "png_scale": png_scale,
        "png_px": [int(round(canvas_w * png_scale)), int(round(canvas_h * png_scale))],
        "entity_count": len(ents),
        "interaction_count": len(ints),
        "compartment_count": len(bands),
        "legend_count": len(legend_items),
        "legend_auto_filled": [it["key"] for it in legend_items if not it.get("declared")],
        "compartments": [{"id": b["id"], "label": b["label"], "kind": b["kind"],
                          "v0": round(b["v0"], 1), "v_size": round(b["v_size"], 1),
                          "count": len(b["entities"])} for b in bands],
        "side_lanes": side_count,
        "same_lanes_per_band": same_count,
        "interaction_categories": cats,
        "entities": ent_boxes,
        "interactions": paths,
        "rendered": render,
        "fonts": {"main": font_main, "bold": font_bold, "italic": font_italic},
        "pdf_vector": pdf_ok and pdf_backend in ("cairosvg", "cairosvg-cli",
                                                 "rsvg-convert", "inkscape"),
        "svg_layers": ["layer-compartments", "layer-interactions", "layer-entities",
                       "layer-legend", "layer-annotations"],
    }
    core.write_json(args.report, report)

    print("== render mechanism ==")
    print("canvas   : %s x %s px (%s)" % (canvas_w, canvas_h, orientation))
    print("entities :", len(ents), "| interactions:", len(ints), "| compartments:", len(bands))
    print("lanes    : side=%d same=%s" % (side_count, same_count))
    print("render   :", render)
    print("wrote    :", args.out_svg, "|", args.out_png, "|", args.out_pdf)
    print("RESULT:", "PASS" if render["png"] else "PARTIAL")
    return 0 if render["png"] else 1


if __name__ == "__main__":
    sys.exit(main())
