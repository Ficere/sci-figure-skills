#!/usr/bin/env python3
"""Asset-mapping helpers: parse assets_map.json robustly and match objects in SVGs."""
from __future__ import annotations

import json
import re
from pathlib import Path

ASSET_KEYS = ("asset", "asset_file", "icon", "file", "source", "src", "svg", "image", "href",
              "asset_path", "icon_file", "asset_svg")
OBJ_KEYS = ("object", "object_id", "name", "label", "id", "stage", "item", "concept",
            "target_object", "subject", "element")
FIG_KEYS = ("figure", "figures", "target", "target_figure", "fig", "figure_id", "in")
PLACE_KEYS = ("x", "y", "width", "height", "scale", "position", "slot", "bbox", "tx", "ty")
COUNT_KEYS = ("count", "min_count", "instances", "n", "quantity")


def norm_token(s: str) -> str:
    s = str(s or "").strip().lower()
    s = re.sub(r"[\s_\-./]+", "-", s)
    return s.strip("-")


def slug_tokens(name: str) -> list[str]:
    base = Path(str(name)).stem
    toks = {norm_token(base), norm_token(base.replace("_", " "))}
    parts = re.split(r"[\s_\-]+", base.lower())
    toks |= {p for p in parts if len(p) >= 3}
    return sorted(t for t in toks if t)


def find_asset_file(name: str, asset_files: list[str]) -> str | None:
    if not name:
        return None
    base = Path(str(name).strip().strip('"\'')).name.lower()
    for f in asset_files:
        if Path(f).name.lower() == base:
            return f
    stem = Path(base).stem
    for f in asset_files:
        if Path(f).stem.lower() == stem:
            return f
    return None


def _as_list(v):
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def parse_asset_map(obj, asset_files: list[str], figure_names: list[str]) -> tuple[list[dict], list[str]]:
    """Return entries [{object, asset, label, target_figure, placement, count, raw_path, missing}]
    and notes. Tolerant of many shapes: {obj: "file.svg"}, {obj: {asset: ...}},
    [{object, asset}], {objects: {...}}, {assets: {...}}, lists of strings, ..."""
    entries: list[dict] = []
    notes: list[str] = []
    fig_tokens = {norm_token(f) for f in figure_names}
    fig_stems = {norm_token(Path(f).stem) for f in figure_names}

    def add(entry: dict):
        entry["object"] = str(entry.get("object") or Path(entry["asset"]).stem)
        af = find_asset_file(entry["asset"], asset_files)
        entry["missing"] = af is None
        if af:
            entry["asset"] = af
        if entry.get("target_figure"):
            tf = str(entry["target_figure"])
            match = None
            for f in figure_names:
                if norm_token(f) == norm_token(tf) or norm_token(Path(f).stem) == norm_token(tf):
                    match = f
                    break
            if match is None:
                base = norm_token(Path(tf).stem)
                if base in fig_stems:
                    match = next(f for f in figure_names if norm_token(Path(f).stem) == base)
            entry["target_figure"] = match or tf
        entries.append(entry)

    def entry_from_string(asset_str: str, hint: str, extra: dict | None = None):
        extra = extra or {}
        e = {"object": extra.get("object") or hint or Path(asset_str).stem,
             "asset": asset_str, "label": extra.get("label") or hint or "",
             "target_figure": extra.get("target_figure"),
             "placement": extra.get("placement"), "count": extra.get("count"),
             "raw_path": extra.get("raw_path", "")}
        add(e)

    def walk(o, hint="", raw_path="", container_keys=()):
        if isinstance(o, str):
            s = o.strip()
            if re.search(r"\.(svg|png|jpe?g|webp)$", s, re.I):
                entry_from_string(s, hint, {"raw_path": raw_path})
            return
        if isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, hint, f"{raw_path}[{i}]")
            return
        if not isinstance(o, dict):
            return
        # dict that directly describes one asset
        asset_val = None
        for k in ASSET_KEYS:
            if k in o and isinstance(o[k], str) and re.search(r"\.(svg|png|jpe?g|webp)$", o[k], re.I):
                asset_val = o[k]
                break
        if asset_val is None:
            for k in ASSET_KEYS:
                if k in o and isinstance(o[k], dict):
                    v = o[k]
                    for kk in ("path", "file", "href", "src", "name"):
                        if isinstance(v.get(kk), str) and re.search(r"\.(svg|png|jpe?g|webp)$", v[kk], re.I):
                            asset_val = v[kk]
                            break
                if asset_val:
                    break
        if asset_val is not None:
            obj = None
            for k in ("object", "object_id", "stage", "item", "concept", "target_object",
                      "subject", "element", "id", "name"):
                if k in o and isinstance(o[k], (str, int)) and str(o[k]).strip():
                    obj = str(o[k])
                    break
            if obj is None and hint:
                obj = hint
            label = o.get("label") or o.get("title") or o.get("display_name") or ""
            target = None
            for k in FIG_KEYS:
                if k in o:
                    vals = _as_list(o[k])
                    target = vals[0] if vals else None
                    if isinstance(target, dict):
                        target = target.get("name") or target.get("id") or target.get("figure")
                    break
            placement = {}
            for k in PLACE_KEYS:
                if k in o and not isinstance(o[k], (dict, list)):
                    placement[k] = o[k]
            if isinstance(o.get("placement") or o.get("position"), dict):
                placement.update(o.get("placement") or o.get("position"))
            count = None
            for k in COUNT_KEYS:
                if k in o and isinstance(o[k], (int, float)):
                    count = int(o[k])
                    break
            entry_from_string(asset_val, hint or (obj or ""),
                              {"object": obj or hint or Path(asset_val).stem,
                               "label": label or obj or hint or "",
                               "target_figure": target, "placement": placement or None,
                               "count": count, "raw_path": raw_path})
            return
        # mapping container: keys are object names / categories
        for k, v in o.items():
            kl = k.lower()
            sub_path = f"{raw_path}.{k}" if raw_path else k
            if kl in ("assets", "objects", "items", "mapping", "map", "elements", "icons",
                      "materials", "styles", "figures"):
                walk(v, hint or (k if kl not in ("assets", "objects", "items", "mapping", "map",
                                                 "elements", "icons", "materials", "styles",
                                                 "figures") else ""), sub_path)
            else:
                new_hint = k if not isinstance(v, (list, dict)) or True else hint
                walk(v, new_hint, sub_path)

    walk(obj, "", "")
    # fallback: if nothing parsed but asset files exist, map each by its stem
    if not entries and asset_files:
        for f in asset_files:
            entry_from_string(f, Path(f).stem, {"raw_path": "fallback:asset_files"})
        notes.append("assets_map gave no usable entries; fell back to asset file stems")
    # merge duplicates by (object, asset, figure)
    merged: dict[tuple, dict] = {}
    for e in entries:
        key = (e["object"], e["asset"], str(e.get("target_figure") or ""))
        if key in merged:
            if e.get("count"):
                merged[key]["count"] = max(int(merged[key].get("count") or 0), int(e["count"]))
            if e.get("placement") and not merged[key].get("placement"):
                merged[key]["placement"] = e["placement"]
        else:
            merged[key] = e
    out = list(merged.values())
    return out, notes


def load_asset_map(brief: dict) -> tuple[list[dict], dict, list[str]]:
    inp = Path(brief["input_dir"])
    rel = brief["files"].get("assets_map") or ""
    raw = {}
    if rel and (inp / rel).is_file():
        try:
            raw = json.loads((inp / rel).read_text(encoding="utf-8", errors="replace"))
        except Exception as e:  # noqa: BLE001
            raw = {"_parse_error": str(e)}
    entries, notes = parse_asset_map(raw, brief["files"].get("assets", []),
                                     [Path(f).stem for f in brief["files"]["figures"]])
    return entries, raw, notes


def match_candidates(root, entries) -> dict:
    """Return for each asset entry the best matching placeholder element(s) in an SVG root.

    Matching looks at element id / class / data-* / inkscape:label / aria-label / text content.
    Returns {'matches': [{object, asset, element, kind, score, by}], 'unmatched': [objects]}.
    """
    import svg_model as M
    elems = list(M.walk(root, skip_defs=True))
    results = []

    def attrs_of(el):
        vals = []
        for k, v in el.attrib.items():
            vals.append((k.split("}")[-1].lower(), str(v)))
        return vals

    for i, e in enumerate(entries):
        obj = e["object"]
        toks = set(slug_tokens(obj)) | set(slug_tokens(e.get("label") or "")) | \
            set(slug_tokens(e["asset"])) | set(slug_tokens(Path(e["asset"]).stem)) | \
            set(slug_tokens(Path(e["asset"]).stem.replace("_", " ")))
        toks = {t for t in toks if len(t) >= 3}
        best = None
        for el in elems:
            tag = M.local(el.tag)
            if tag in ("svg", "defs", "style", "title", "desc", "metadata"):
                continue
            score, by = 0, ""
            for k, v in attrs_of(el):
                if k in ("id", "class", "data-object", "data-asset", "data-name", "data-id",
                         "data-icon", "label", "aria-label", "role") or k.startswith("data-"):
                    nv = norm_token(v)
                    if nv in toks:
                        score = max(score, 100 if k == "data-object" else (95 if k == "id" else 80))
                        by = f"{k}={v}"
                    else:
                        for t in toks:
                            if t and (t in nv or nv in t) and len(t) >= 3:
                                score = max(score, 60)
                                by = f"{k}~{v}"
            if tag in ("text", "tspan"):
                txt = norm_token(M.element_text(el))
                if txt:
                    if txt in toks:
                        score = max(score, 55)
                        by = f"text={M.element_text(el)[:30]}"
                    else:
                        for t in toks:
                            if t and t in txt and len(t) >= 3:
                                score = max(score, 40)
                                by = f"text~{M.element_text(el)[:30]}"
            if score > 0 and (best is None or score > best[0]):
                best = (score, el, by, tag)
        if best:
            results.append({"object": obj, "asset": e["asset"], "element": best[1],
                            "kind": best[3], "score": best[0], "by": best[2],
                            "label": e.get("label") or ""})
    return results
