#!/usr/bin/env python3
"""Apply the style profile to every series figure and insert/replace mapped assets.

Usage:
    python3 scripts/apply_style.py --work /app/work [--figure NAME ...] [--allow-append]
                                   [--no-append]

Reads <work>/case_brief.json, style_config.json, inventory.json; reads input SVGs.
Writes <work>/normalized/<figure>.svg + <work>/changes/<figure>.json and
<work>/apply_summary.json. It only changes presentation attributes (colours, fonts,
font sizes, stroke widths), text content via terms.csv canonical forms, and replaces
in-place placeholders with mapped assets; geometry, element positions, orientation and
labels are preserved. Content is never invented.
"""
from __future__ import annotations

import argparse
import base64
import copy
import csv
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import svg_model as M  # noqa: E402
import assets as A  # noqa: E402


# ---------------- colours ----------------
def color_stats(hx: str):
    r, g, b = M.hex_to_rgb(hx)
    mx, mn = max(r, g, b), min(r, g, b)
    lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
    sat = 0 if mx == 0 else (mx - mn) / mx
    return lum, sat


def is_neutral(hx: str) -> bool:
    lum, sat = color_stats(hx)
    return sat < 0.14 or lum < 0.14 or lum > 0.9


class Colorizer:
    def __init__(self, profile):
        self.palette = list(profile.get("palette_hex") or [])
        self.direct = dict(profile.get("color_direct_map") or {})
        self.mapping: dict[str, dict] = {}
        self.kept: dict[str, int] = {}

    def map(self, hx: str | None) -> str | None:
        if not hx:
            return hx
        if hx in self.direct:
            new = self.direct[hx]
        elif hx in self.palette:
            new = hx
        elif not self.palette:
            new = hx
        else:
            best = min(self.palette, key=lambda p: M.color_distance(hx, p))
            d = M.color_distance(hx, best)
            if is_neutral(hx) and d > 90:
                self.kept[hx] = self.kept.get(hx, 0) + 1
                return hx
            new = best
        if new != hx:
            rec = self.mapping.setdefault(hx, {"to": new, "count": 0})
            rec["count"] += 1
        return new


def replace_color_in_value(val: str, colorizer: Colorizer) -> str:
    """Map colour tokens inside an arbitrary value string (style decl / attribute value)."""
    if val is None:
        return val
    s = val.strip()
    hx = M.normalize_color(s)
    if hx:
        new = colorizer.map(hx)
        return new if new else val
    # mixed value (e.g. shorthand with gradient fallback): replace colour-like tokens
    def repl(m):
        h = M.normalize_color(m.group(0))
        if not h:
            return m.group(0)
        new = colorizer.map(h)
        return new or m.group(0)
    return re.sub(r"#[0-9a-fA-F]{3,8}\b|rgba?\([^)]*\)", repl, val)


COLOR_DECLS = ("fill", "stroke", "stop-color", "flood-color", "lighting-color", "color",
               "background-color")


# ---------------- terms.csv ----------------
VARIANT_WORDS = ("variant", "wrong", "old", "deprecated", "alias", "synonym", "nonstandard",
                 "non-standard", "from", "src", "source", "错误", "别名", "变体", "旧", "非规范",
                 "不统一", "误写", "别字", "俗名", "旧称")
CANON_WORDS = ("canonical", "preferred", "correct", "standard", "target", "to", "规范", "标准",
               "正确", "首选", "正式", "统一", "新称")


def load_terms(brief: dict) -> dict:
    rel = brief["files"].get("terms") or ""
    out = {"file": rel, "mode": "none", "pairs": [], "glossary": [], "columns": [],
           "sheet_rows": 0}
    if not rel:
        return out
    p = Path(brief["input_dir"]) / rel
    if not p.is_file():
        return out
    raw = p.read_text(encoding="utf-8-sig", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(raw[:2000], delimiters=",;\t|")
        rows = list(csv.reader(raw.splitlines(), dialect))
    except Exception:  # noqa: BLE001
        rows = list(csv.reader(raw.splitlines()))
    rows = [[c.strip() for c in r] for r in rows if any(c.strip() for c in r)]
    if not rows:
        return out
    out["sheet_rows"] = len(rows)
    header = None
    first = [c.lower() for c in rows[0]]
    looks_header = any(re.search(r"[a-z\u4e00-\u9fff]{3,}", c) for c in first) and not any(
        c.startswith("#") for c in rows[0][:1])
    data = rows
    if looks_header:
        header = first
        data = rows[1:]
    out["columns"] = header or []
    if not header or len(header) < 2:
        out["mode"] = "glossary"
        out["glossary"] = data[:200]
        return out
    vcol = ccol = None
    for i, h in enumerate(header):
        if vcol is None and any(w in h for w in VARIANT_WORDS):
            vcol = i
        if ccol is None and any(w in h for w in CANON_WORDS):
            ccol = i
    if vcol is None and ccol is not None:
        # canonical column named; the other non-figure column is the variant
        cands = [i for i in range(len(header)) if i != ccol and
                 not any(w in header[i] for w in ("note", "figure", "comment", "备注", "说明"))]
        vcol = cands[0] if cands else None
    if vcol is not None and ccol is not None and vcol != ccol:
        out["mode"] = "replace"
        for r in data:
            if len(r) <= max(vcol, ccol):
                continue
            v, c = r[vcol].strip(), r[ccol].strip()
            if v and c and v != c:
                out["pairs"].append({"variant": v, "canonical": c})
    else:
        out["mode"] = "glossary"
        out["glossary"] = data[:200]
    return out


def apply_terms_to_text(text: str, terms: dict, log: dict) -> str:
    if not text or terms.get("mode") != "replace":
        return text
    orig = text
    stripped = text.strip()
    lead = text[:len(text) - len(text.lstrip())]
    trail = text[len(text.rstrip()):]
    for pair in terms["pairs"]:
        v, c = pair["variant"], pair["canonical"]
        if stripped.casefold() == v.casefold():
            stripped = c
            log[v] = log.get(v, 0) + 1
            continue
        if v.isascii():
            pat = re.compile(r"(?<![A-Za-z0-9])" + re.escape(v) + r"(?![A-Za-z0-9])", re.I)
            if pat.search(stripped):
                stripped = pat.sub(c, stripped)
                log[v] = log.get(v, 0) + 1
        else:
            if v in stripped:
                stripped = stripped.replace(v, c)
                log[v] = log.get(v, 0) + 1
    out = lead + stripped + trail
    return out if out != orig else orig


# ---------------- asset insertion ----------------
class AssetLibrary:
    def __init__(self, brief):
        self.inp = Path(brief["input_dir"])
        self.cache: dict[str, dict] = {}

    def get(self, rel: str) -> dict:
        if rel in self.cache:
            return self.cache[rel]
        p = self.inp / rel
        info = {"rel": rel, "kind": "svg", "canvas": {"x": 0, "y": 0, "width": 64, "height": 64},
                "children": [], "defs": [], "texts": []}
        if p.suffix.lower() == ".svg":
            root, _ = M.parse_svg(p)
            c = M.canvas_size(root)
            info["canvas"] = c
            prefix = "asset_" + re.sub(r"[^A-Za-z0-9]+", "_", Path(rel).stem) + "_"
            info["prefix"] = prefix
            defs = []
            children = []
            for ch in list(root):
                tag = M.local(ch.tag)
                if tag in ("defs",):
                    defs.append(ch)
                elif tag in ("title", "desc", "metadata", "style"):
                    continue
                else:
                    children.append(ch)
            # prefix ids in defs and content, rewrite refs
            all_nodes = defs + children
            ids = []
            for d in all_nodes:
                for el in d.iter():
                    i = M.get_attr(el, "id")
                    if i:
                        ids.append(i)
            for d in all_nodes:
                for el in d.iter():
                    i = M.get_attr(el, "id")
                    if i:
                        M.set_attr(el, "id", prefix + i)
                    for k, v in list(el.attrib.items()):
                        if k.endswith("href"):
                            nv = v
                            for oid in ids:
                                nv = nv.replace("#" + oid, "#" + prefix + oid)
                            el.attrib[k] = nv
                        elif "url(#" in v:
                            nv = v
                            for oid in ids:
                                nv = nv.replace("url(#" + oid + ")", "url(#" + prefix + oid + ")")
                            el.attrib[k] = nv
            info["defs"] = defs
            info["children"] = children
        elif p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
            info["kind"] = "raster"
            info["data_uri"] = "data:image/%s;base64,%s" % (
                "png" if p.suffix.lower() == ".png" else "jpeg",
                base64.b64encode(p.read_bytes()).decode("ascii"))
            # raster natural size if Pillow available
            try:
                from PIL import Image  # type: ignore
                with Image.open(p) as im:
                    info["canvas"] = {"x": 0, "y": 0, "width": im.width, "height": im.height}
            except Exception:  # noqa: BLE001
                pass
        self.cache[rel] = info
        return info


def ensure_defs(root) -> ET.Element:
    for ch in list(root):
        if M.local(ch.tag) == "defs":
            return ch
    d = ET.Element("{%s}defs" % M.SVG_NS)
    root.insert(0, d)
    return d


def insert_asset_defs(root, lib: AssetLibrary, rel: str) -> None:
    info = lib.get(rel)
    if not info.get("defs"):
        return
    d = ensure_defs(root)
    existing_ids = {M.get_attr(e, "id") for e in d.iter() if M.get_attr(e, "id")}
    for defs_el in info["defs"]:
        for ch in list(defs_el):
            if M.get_attr(ch, "id") in existing_ids:
                continue
            d.append(copy.deepcopy(ch))


def asset_group(lib: AssetLibrary, rel: str, obj: str, ox: float, oy: float, s: float) -> ET.Element:
    info = lib.get(rel)
    vx, vy = info["canvas"]["x"], info["canvas"]["y"]
    g = ET.Element("{%s}g" % M.SVG_NS)
    g.set("data-asset", rel)
    g.set("data-object", obj)
    g.set("transform", "translate(%.4f %.4f) scale(%.6f)" % (ox - vx * s, oy - vy * s, s))
    if info["kind"] == "raster":
        img = ET.SubElement(g, "{%s}image" % M.SVG_NS)
        img.set("x", "0"); img.set("y", "0")
        img.set("width", str(info["canvas"]["width"]))
        img.set("height", str(info["canvas"]["height"]))
        img.set("preserveAspectRatio", "xMidYMid meet")
        img.set("{%s}href" % M.XLINK_NS, info.get("data_uri", ""))
    else:
        for ch in info["children"]:
            g.append(copy.deepcopy(ch))
    return g


def children_bbox_local(el: ET.Element):
    xs, ys = [], []
    for ch in list(el):
        b = M.element_bbox(ch)
        if b:
            xs += [b[0], b[2]]; ys += [b[1], b[3]]
        if M.local(ch.tag) in ("g", "a", "switch"):
            bb = M.group_bbox(ch)
            if bb:
                xs += [bb[0], bb[2]]; ys += [bb[1], bb[3]]
        for sub in ch.iter():
            if sub is ch:
                continue
            if M.local(sub.tag) in ("g", "a", "switch"):
                bb = M.group_bbox(sub)
                if bb:
                    xs += [bb[0], bb[2]]; ys += [bb[1], bb[3]]
            elif M.local(sub.tag) in M.SHAPE_TAGS:
                b = M.element_bbox(sub)
                if b:
                    xs += [b[0], b[2]]; ys += [b[1], b[3]]
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def parent_map(root):
    return {id(c): p for p in root.iter() for c in list(p)}


def count_asset_instances(root, rel: str, obj: str | None = None) -> int:
    n = 0
    for el in root.iter():
        if M.local(el.tag) == "g" and el.attrib.get("data-asset") == rel and (
                obj is None or el.attrib.get("data-object") == obj):
            n += 1
    return n


def replace_placeholder(root, el, entry, lib: AssetLibrary, action_log: list) -> bool:
    rel = entry["asset"]; obj = entry["object"]
    info = lib.get(rel)
    aw, ah = info["canvas"]["width"], info["canvas"]["height"]
    tag = M.local(el.tag)
    pm = parent_map(root)
    parent = pm.get(id(el))
    if parent is None:
        return False
    try:
        idx = list(parent).index(el)
    except ValueError:
        return False
    insert_asset_defs(root, lib, rel)
    if tag == "g":
        keep_text = [ch for ch in list(el) if M.local(ch.tag) in ("text", "tspan", "title", "desc")]
        replace_kids = [ch for ch in list(el) if M.local(ch.tag) not in ("text", "tspan", "title", "desc")]
        # bbox over the non-text (graphic) placeholder children only
        xs, ys = [], []
        for ch in replace_kids:
            b = M.element_bbox(ch)
            if b:
                xs += [b[0], b[2]]; ys += [b[1], b[3]]
            if M.local(ch.tag) in ("g", "a", "switch"):
                bb = M.group_bbox(ch)
                if bb:
                    xs += [bb[0], bb[2]]; ys += [bb[1], bb[3]]
            for sub in ch.iter():
                if sub is not ch and M.local(sub.tag) in M.SHAPE_TAGS:
                    b = M.element_bbox(sub)
                    if b:
                        xs += [b[0], b[2]]; ys += [b[1], b[3]]
        if xs:
            bbox = (min(xs), min(ys), max(xs), max(ys))
        else:
            bbox = (0.0, 0.0, aw, ah)
        x0, y0, x1, y1 = bbox
        tw, th = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
        s = min(tw / aw if aw else 1, th / ah if ah else 1)
        s = s if 0 < s < 1e6 else 1.0
        ox = x0 + (tw - aw * s) / 2
        oy = y0 + (th - ah * s) / 2
        for ch in replace_kids:
            el.remove(ch)
        el.insert(0, asset_group(lib, rel, obj, ox, oy, s))
        action_log.append({"object": obj, "asset": rel, "action": "replaced_group_children",
                           "by": entry.get("_match_by", ""), "scale": round(s, 4)})
        return True
    if tag == "rect":
        x = M.numeric(M.get_attr(el, "x"), 0) or 0
        y = M.numeric(M.get_attr(el, "y"), 0) or 0
        w = M.numeric(M.get_attr(el, "width"), 0) or 0
        h = M.numeric(M.get_attr(el, "height"), 0) or 0
        if w <= 0 or h <= 0:
            w, h = aw, ah
        s = min(w / aw if aw else 1, h / ah if ah else 1) or 1.0
        ox = x + (w - aw * s) / 2
        oy = y + (h - ah * s) / 2
        wrapper = asset_group(lib, rel, obj, ox, oy, s)
        parent[idx] = wrapper
        action_log.append({"object": obj, "asset": rel, "action": "replaced_rect",
                           "by": entry.get("_match_by", ""), "scale": round(s, 4)})
        return True
    if tag == "use":
        x = M.numeric(M.get_attr(el, "x"), 0) or 0
        y = M.numeric(M.get_attr(el, "y"), 0) or 0
        wrapper = asset_group(lib, rel, obj, x, y, 1.0)
        parent[idx] = wrapper
        action_log.append({"object": obj, "asset": rel, "action": "replaced_use",
                           "by": entry.get("_match_by", ""), "scale": 1.0})
        return True
    if tag in ("text", "tspan"):
        x = M.numeric(M.get_attr(el, "x"), 0) or 0
        y = M.numeric(M.get_attr(el, "y"), 14) or 14
        fs = M.numeric(M.get_attr(parent if tag == "tspan" else el, "font-size"), 14) or 14
        s = min(1.0, 36.0 / ah) if ah else 0.5
        if s <= 0:
            s = 0.5
        wrapper = asset_group(lib, rel, obj, x, y - fs - 2 - ah * s, s)
        parent.insert(idx, wrapper)
        action_log.append({"object": obj, "asset": rel, "action": "inserted_icon_above_label",
                           "by": entry.get("_match_by", ""), "scale": round(s, 4)})
        return True
    bbox = M.element_bbox(el)
    if bbox:
        x0, y0, x1, y1 = bbox
        w, h = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
        s = min(w / aw if aw else 1, h / ah if ah else 1) or 1.0
        wrapper = asset_group(lib, rel, obj, x0 + (w - aw * s) / 2, y0 + (h - ah * s) / 2, s)
        parent[idx] = wrapper
        action_log.append({"object": obj, "asset": rel, "action": "replaced_shape",
                           "by": entry.get("_match_by", ""), "scale": round(s, 4)})
        return True
    return False


def append_asset_strip(root, brief, entries, lib: AssetLibrary, action_log, fig_name, canvas):
    """Append assets that have no placeholder anywhere, in a strip at the bottom."""
    items = [e for e in entries if e.get("_append_figure") == fig_name]
    if not items:
        return
    # content bbox
    xs, ys = [], []
    for ch in list(root):
        t = M.local(ch.tag)
        if t in ("defs", "style", "title", "desc", "metadata"):
            continue
        b = M.element_bbox(ch)
        if b:
            xs += [b[0], b[2]]; ys += [b[1], b[3]]
        if t in ("g", "a", "switch"):
            bb = M.group_bbox(ch)
            if bb:
                xs += [bb[0], bb[2]]; ys += [bb[1], bb[3]]
    max_y = max(ys) if ys else 0.0
    icon_h = 40.0
    gap = 18.0
    x = 16.0
    y_base = max_y + 14
    total_w = 0.0
    for e in items:
        info = lib.get(e["asset"])
        aw, ah = info["canvas"]["width"], info["canvas"]["height"]
        s = min(1.0, icon_h / ah) if ah else 0.6
        w = aw * s
        label = e.get("label") or e["object"]
        total_w += w + gap
    canvas_w, canvas_h = canvas["width"], canvas["height"]
    need_h = y_base + icon_h + 26
    need_w = 16 + total_w
    if need_h > canvas_h or need_w > canvas_w:
        new_w = max(canvas_w, need_w)
        new_h = max(canvas_h, need_h)
        vb = (M.get_attr(root, "viewBox") or "").replace(",", " ").split()
        if len(vb) == 4:
            root.set("viewBox", f"{vb[0]} {vb[1]} {new_w:g} {new_h:g}")
        M.set_attr(root, "width", f"{new_w:g}")
        M.set_attr(root, "height", f"{new_h:g}")
        action_log.append({"action": "extended_canvas_for_asset_strip",
                           "from": [canvas_w, canvas_h], "to": [new_w, new_h]})
        canvas["width"], canvas["height"] = new_w, new_h
    for e in items:
        info = lib.get(e["asset"])
        aw, ah = info["canvas"]["width"], info["canvas"]["height"]
        s = min(1.0, icon_h / ah) if ah else 0.6
        w = aw * s
        insert_asset_defs(root, lib, e["asset"])
        wrapper = asset_group(lib, e["asset"], e["object"], x, y_base, s)
        root.append(wrapper)
        label = e.get("label") or e["object"]
        txt = ET.SubElement(root, "{%s}text" % M.SVG_NS)
        txt.set("x", f"{x + w / 2:g}")
        txt.set("y", f"{y_base + icon_h + 14:g}")
        txt.set("text-anchor", "middle")
        txt.set("font-size", "11")
        txt.set("fill", "#333333")
        txt.text = str(label)
        action_log.append({"object": e["object"], "asset": e["asset"], "action": "appended_in_strip",
                           "label": label})
        x += w + gap


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--figure", action="append", default=[])
    ap.add_argument("--allow-append", dest="append", action="store_true", default=True)
    ap.add_argument("--no-append", dest="append", action="store_false")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    work = Path(a.work)
    brief = json.loads((work / "case_brief.json").read_text(encoding="utf-8"))
    profile = json.loads((work / "style_config.json").read_text(encoding="utf-8"))
    inv = json.loads((work / "inventory.json").read_text(encoding="utf-8"))
    inp = Path(brief["input_dir"])
    colorizer = Colorizer(profile)
    families = profile["fonts"]["families"]
    canon_font = families[0] if families else None
    sizes = profile["fonts"].get("sizes") or []
    size_snap = bool(profile["fonts"].get("size_snap")) and bool(sizes)
    strokes = profile.get("stroke_widths") or []
    background = profile.get("background")
    entries, raw_map, amap_notes = A.load_asset_map(brief)
    for e in entries:
        if e.get("target_figure"):
            e["target_figure"] = Path(str(e["target_figure"])).stem
    terms = load_terms(brief)
    lib = AssetLibrary(brief)

    norm_dir = work / "normalized"
    chg_dir = work / "changes"
    norm_dir.mkdir(parents=True, exist_ok=True)
    chg_dir.mkdir(parents=True, exist_ok=True)
    figures = brief["files"]["figures"]
    if a.figure:
        figures = [f for f in figures if Path(f).stem in a.figure or f in a.figure]
    placed: dict[tuple, int] = {}
    per_figure = {}
    matched_entries: dict[tuple, bool] = {}

    for rel in figures:
        name = Path(rel).stem
        root, _ = M.parse_svg(inp / rel)
        canvas = M.canvas_size(root)
        changes = {"figure": name, "input": rel, "color_map": {}, "color_kept_neutral": {},
                   "font_map": {}, "font_size_map": {}, "stroke_width_map": {},
                   "term_replacements": {}, "assets": [], "background_forced": 0,
                   "notes": []}
        # --- CSS rules: rewrite <style> content
        css_rules = M.parse_css(root)
        for style_el in root.iter():
            if M.local(style_el.tag) != "style" or not (style_el.text or "").strip():
                continue
            new_css = []
            for sel, decls in css_rules:
                nd = dict(decls)
                for k in list(nd):
                    if k in COLOR_DECLS:
                        nd[k] = replace_color_in_value(nd[k], colorizer)
                    elif k == "font-family" and canon_font:
                        nd[k] = canon_font
                    elif k == "font-size" and size_snap:
                        v = M.numeric(nd[k])
                        if v is not None:
                            best = min(sizes, key=lambda s: abs(s - v))
                            if abs(best - v) > 1e-6:
                                changes["font_size_map"]["%g" % v] = "%g" % best
                            nd[k] = "%g" % best
                    elif k == "stroke-width" and strokes:
                        v = M.numeric(nd[k])
                        if v is not None:
                            best = min(strokes, key=lambda s: abs(s - v))
                            if abs(best - v) > 1e-6:
                                changes["stroke_width_map"]["%g" % v] = "%g" % best
                            nd[k] = "%g" % best
                new_css.append(sel + " { " + "; ".join(f"{k}: {v}" for k, v in nd.items()) + "; }")
            style_el.text = "\n" + "\n".join(new_css) + "\n"

        # --- elements
        for el in list(root.iter()):
            tag = M.local(el.tag)
            if tag in ("style", "script", "metadata"):
                continue
            # direct presentation attributes
            for attr in ("fill", "stroke", "stop-color", "flood-color", "color"):
                raw = el.attrib.get(attr)
                if raw is not None:
                    newv = replace_color_in_value(raw, colorizer)
                    if newv != raw:
                        el.attrib[attr] = newv
            # style attribute declarations
            st = el.attrib.get("style")
            if st:
                decls = []
                for part in st.split(";"):
                    if ":" not in part:
                        continue
                    k, v = part.split(":", 1)
                    k, v = k.strip(), v.strip()
                    if k in COLOR_DECLS:
                        v = replace_color_in_value(v, colorizer)
                    elif k == "font-family" and canon_font:
                        if v != canon_font:
                            changes["font_map"][v] = canon_font
                        v = canon_font
                    elif k == "font-size" and size_snap and tag in ("text", "tspan"):
                        n = M.numeric(v)
                        if n is not None:
                            best = min(sizes, key=lambda s: abs(s - n))
                            if abs(best - n) > 1e-6:
                                changes["font_size_map"]["%g" % n] = "%g" % best
                            v = "%g" % best
                    elif k == "stroke-width" and strokes:
                        n = M.numeric(v)
                        if n is not None:
                            best = min(strokes, key=lambda s: abs(s - n))
                            if abs(best - n) > 1e-6:
                                changes["stroke_width_map"]["%g" % n] = "%g" % best
                            v = "%g" % best
                    decls.append(f"{k}: {v}")
                el.attrib["style"] = "; ".join(decls)

            # font family on every element that declares one (text inherits too)
            cur_fam = el.attrib.get("font-family")
            if canon_font and cur_fam is not None:
                if cur_fam != canon_font:
                    changes["font_map"][cur_fam] = canon_font
                el.attrib["font-family"] = canon_font
            if tag in ("text", "tspan"):
                # font family (ensure text carries the canonical family)
                if canon_font:
                    el.attrib["font-family"] = canon_font
                # font size snap
                if size_snap:
                    fs = el.attrib.get("font-size")
                    if fs is not None:
                        n = M.numeric(fs)
                        if n is not None:
                            best = min(sizes, key=lambda s: abs(s - n))
                            if abs(best - n) > 1e-6:
                                changes["font_size_map"]["%g" % n] = "%g" % best
                            el.attrib["font-size"] = "%g" % best
                # terms on leaf texts only (no element children)
                if len(list(el)) == 0 and (el.text or "").strip():
                    nt = apply_terms_to_text(el.text, terms, changes["term_replacements"])
                    if nt != el.text:
                        el.text = nt
            # stroke width (only when element actually strokes)
            has_stroke = M.normalize_color(el.attrib.get("stroke")) or (
                "stroke" in el.attrib and el.attrib.get("stroke") not in ("none",))
            if has_stroke and strokes:
                sw = el.attrib.get("stroke-width")
                cur = M.numeric(sw) if sw is not None else 1.0
                if cur is not None:
                    best = min(strokes, key=lambda s: abs(s - cur))
                    if abs(best - cur) > 1e-6 or sw is None:
                        if sw is not None and abs(best - cur) > 1e-6:
                            changes["stroke_width_map"]["%g" % cur] = "%g" % best
                        el.attrib["stroke-width"] = "%g" % best
            # background rect
            if background and tag == "rect":
                x = M.numeric(M.get_attr(el, "x"), 0) or 0
                y = M.numeric(M.get_attr(el, "y"), 0) or 0
                w = M.numeric(M.get_attr(el, "width"), 0) or 0
                h = M.numeric(M.get_attr(el, "height"), 0) or 0
                ident = ((M.get_attr(el, "id") or "") + " " + (M.get_attr(el, "class") or "")).lower()
                is_bg = ("background" in ident or "bg" in ident or
                         (x <= 0.5 and y <= 0.5 and w >= canvas["width"] * 0.98 and
                          h >= canvas["height"] * 0.98))
                if is_bg and el.attrib.get("fill") and M.normalize_color(el.attrib.get("fill")):
                    if el.attrib.get("fill") != background:
                        el.attrib["fill"] = background
                        changes["background_forced"] += 1

        # --- assets: match and replace placeholders
        if entries:
            matches = A.match_candidates(root, entries)
            by_key = {(e["object"], e["asset"]): e for e in entries}
            used_keys = set()
            for m in matches:
                e = by_key.get((m["object"], m["asset"]))
                if not e:
                    continue
                if e.get("target_figure") and e["target_figure"] != name:
                    continue
                e2 = dict(e)
                e2["_match_by"] = m["by"]
                ok = replace_placeholder(root, m["element"], e2, lib, changes["assets"])
                if ok:
                    key = (e["object"], e["asset"])
                    matched_entries[key] = True
                    placed[key] = placed.get(key, 0) + 1
                    used_keys.add(key)
                    # mark all elements that still match this object to avoid double replace
            # multiplicity: count >= required
            for e in entries:
                if e.get("count") and (e.get("target_figure") in (None, "", name)):
                    key = (e["object"], e["asset"])
                    cur = count_asset_instances(root, e["asset"], e["object"])
                    need = int(e["count"])
                    if cur < need and cur > 0:
                        wrappers = [el for el in root.iter() if M.local(el.tag) == "g" and
                                    el.attrib.get("data-asset") == e["asset"] and
                                    el.attrib.get("data-object") == e["object"]]
                        w = wrappers[0]
                        pm = parent_map(root)
                        p = pm.get(id(w))
                        if p is not None:
                            info = lib.get(e["asset"])
                            bbox = M.group_bbox(w) or (0, 0, info["canvas"]["width"], info["canvas"]["height"])
                            dx = (bbox[2] - bbox[0]) + 8
                            for k in range(need - cur):
                                cl = copy.deepcopy(w)
                                M.set_attr(cl, "transform", "translate(%.2f 0) " % (dx * (k + 1)) +
                                           (M.get_attr(w, "transform") or ""))
                                p.append(cl)
                            placed[key] = placed.get(key, 0) + (need - cur)
                            changes["assets"].append({"object": e["object"], "asset": e["asset"],
                                                      "action": "duplicated_for_count",
                                                      "count_required": need})
                elif e.get("count") and e.get("target_figure") not in (None, "", name):
                    pass
            # remember unmatched for the append pass
            for e in entries:
                key = (e["object"], e["asset"])
                if not matched_entries.get(key):
                    e["_append_figure"] = e.get("target_figure") or figures[0]
        # --- appended strip for still-unplaced assets
        if entries and a.append:
            to_append = [e for e in entries if e.get("_append_figure") == name and
                         not matched_entries.get((e["object"], e["asset"]))]
            if to_append:
                append_asset_strip(root, brief, to_append, lib, changes["assets"], name, canvas)
                for e in to_append:
                    matched_entries[(e["object"], e["asset"])] = True
                    placed[(e["object"], e["asset"])] = placed.get((e["object"], e["asset"]), 0) + 1

        # --- normalise inserted asset subtrees with the same rules
        def normalize_asset_subtree(g):
            for ael in g.iter():
                atag = M.local(ael.tag)
                for attr in ("fill", "stroke", "stop-color", "flood-color", "color"):
                    raw = ael.attrib.get(attr)
                    if raw is not None:
                        nv = replace_color_in_value(raw, colorizer)
                        if nv != raw:
                            ael.attrib[attr] = nv
                ast = ael.attrib.get("style")
                if ast:
                    decls = []
                    for part in ast.split(";"):
                        if ":" not in part:
                            continue
                        k, v = part.split(":", 1)
                        k, v = k.strip(), v.strip()
                        if k in COLOR_DECLS:
                            v = replace_color_in_value(v, colorizer)
                        elif k == "font-family" and canon_font:
                            v = canon_font
                        elif k == "font-size" and size_snap:
                            n = M.numeric(v)
                            if n is not None:
                                v = "%g" % min(sizes, key=lambda x: abs(x - n))
                        elif k == "stroke-width" and strokes:
                            n = M.numeric(v)
                            if n is not None:
                                v = "%g" % min(strokes, key=lambda x: abs(x - n))
                        decls.append(f"{k}: {v}")
                    ael.attrib["style"] = "; ".join(decls)
                if atag in ("text", "tspan"):
                    if canon_font:
                        ael.attrib["font-family"] = canon_font
                    if size_snap and ael.attrib.get("font-size") is not None:
                        n = M.numeric(ael.attrib.get("font-size"))
                        if n is not None:
                            ael.attrib["font-size"] = "%g" % min(sizes, key=lambda x: abs(x - n))
                if strokes and ael.attrib.get("stroke") and ael.attrib.get("stroke") != "none":
                    cur = M.numeric(ael.attrib.get("stroke-width"), 1.0)
                    if cur is not None:
                        ael.attrib["stroke-width"] = "%g" % min(strokes, key=lambda x: abs(x - cur))
            return g

        if entries:
            for ael in list(root.iter()):
                if M.local(ael.tag) == "g" and ael.attrib.get("data-asset"):
                    normalize_asset_subtree(ael)

        # --- counts / labels after
        labels_after = [M.element_text(el) for el in root.iter() if M.local(el.tag) == "text"]
        changes["labels_before"] = [x["text"] for x in inv["figures"].get(rel, {}).get("labels", [])]
        changes["labels_after"] = labels_after
        changes["canvas_after"] = M.canvas_size(root)
        changes["color_map"] = colorizer.mapping
        changes["color_kept_neutral"] = colorizer.kept
        changes["font_family_canonical"] = canon_font
        changes["terms_mode"] = terms.get("mode")
        out_svg = norm_dir / f"{name}.svg"
        M.write_svg(root, out_svg)
        changes["output_svg"] = str(out_svg)
        (chg_dir / f"{name}.json").write_text(json.dumps(changes, ensure_ascii=False, indent=1),
                                              encoding="utf-8")
        per_figure[name] = changes
        if not a.quiet:
            print(f"[{name}] colors mapped={len(changes['color_map'])} kept_neutral={len(changes['color_kept_neutral'])} "
                  f"fonts={changes['font_map']} sizes={changes['font_size_map']} strokes={changes['stroke_width_map']} "
                  f"terms={changes['term_replacements']} assets={[x['action'] for x in changes['assets']]}")

    summary = {
        "case_id": brief["case_id"],
        "figures": figures,
        "per_figure": per_figure,
        "asset_entries": [{k: v for k, v in e.items() if not k.startswith("_")} for e in entries],
        "asset_map_notes": amap_notes,
        "asset_placements": [{"object": k[0], "asset": k[1], "count": v} for k, v in placed.items()],
        "asset_unplaced": [{"object": e["object"], "asset": e["asset"]}
                           for e in entries if (e["object"], e["asset"]) not in placed],
        "terms": {k: v for k, v in terms.items() if k != "glossary"},
        "style_source": profile.get("style_file", ""),
    }
    (work / "apply_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1),
                                             encoding="utf-8")
    if not a.quiet:
        print("placed assets:", summary["asset_placements"], "| unplaced:", summary["asset_unplaced"])
        print("wrote", work / "apply_summary.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
