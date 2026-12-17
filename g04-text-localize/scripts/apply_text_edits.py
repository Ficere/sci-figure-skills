#!/usr/bin/env python3
"""apply_text_edits.py (G04) - replace figure text labels in place.

Usage:
  python3 /skills/weekly-skill/scripts/apply_text_edits.py \
      --base /input/original.png --spec /app/work/text_edits.json \
      --out /app/output/figure.png --report /app/work/text_edit_report.json \
      [--font-rules /input/font_rules.json]

Guarantee: every pixel outside the union of the item bboxes stays bit-identical
to the base image.  Each item erases only "ink" pixels inside its bbox (so box
borders / gradients survive), then draws the new text at the old visual scale
(or at an explicit font_size), wrapping/shrinking to fit the bbox.  Text that
still does not fit is flagged (fits=false) so finalize can refuse delivery.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figlib  # noqa: E402

try:
    import numpy as np
except Exception:
    np = None


def die(msg, code=2):
    print("ERROR:", msg, file=sys.stderr)
    sys.exit(code)


def parse_bbox(r):
    if isinstance(r, dict):
        if "bbox" in r:
            return parse_bbox(r["bbox"])
        if all(k in r for k in ("x", "y", "w", "h")):
            return int(r["x"]), int(r["y"]), int(r["x"]) + int(r["w"]), int(r["y"]) + int(r["h"])
        if all(k in r for k in ("x0", "y0", "x1", "y1")):
            return int(r["x0"]), int(r["y0"]), int(r["x1"]), int(r["y1"])
    if isinstance(r, (list, tuple)) and len(r) == 4:
        return tuple(int(v) for v in r)
    die("bad bbox: %r" % (r,))


def clamp(region, W, H):
    x0, y0, x1, y1 = region
    x0, x1 = sorted((max(0, x0), min(W, x1)))
    y0, y1 = sorted((max(0, y0), min(H, y1)))
    if x1 <= x0 or y1 <= y0:
        die("empty bbox after clamping: %r" % (region,))
    return x0, y0, x1, y1


def hex_rgb(s, default=(0, 0, 0)):
    if not s:
        return default
    if isinstance(s, (list, tuple)) and len(s) >= 3:
        return tuple(int(v) for v in s[:3])
    s = str(s).strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    try:
        return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return default


def mode_colour(region, quant=16):
    flat = region.reshape(-1, 3).astype(np.int32)
    q = (flat // quant) * quant + quant // 2
    uniq, idx, counts = np.unique(q, axis=0, return_inverse=True, return_counts=True)
    top = int(np.argmax(counts))
    sel = flat[idx == top]
    if sel.size == 0:
        return (255, 255, 255)
    return tuple(int(v) for v in np.median(sel, axis=0))


def resolve_font_rule(font_rules, text):
    """Pick a font path from font_rules.json hints (best effort, glyph-checked)."""
    if not isinstance(font_rules, dict):
        return ""
    cjk = figlib.has_cjk(text)
    sample = "\u56fe" if cjk else "A"

    def usable(p):
        return bool(p) and figlib.glyph_ok(str(p), sample)

    keys = ["cjk_font", "chinese_font", "zh_font", "font_cjk"] if cjk else \
        ["latin_font", "english_font", "en_font", "font_latin"]
    for k in keys:
        v = font_rules.get(k)
        if v:
            pth = v if Path(str(v)).exists() else figlib.fc_match(str(v))
            if usable(pth):
                return str(pth)
    for k in ("font", "font_family", "font_path", "font_file", "family"):
        v = font_rules.get(k)
        if isinstance(v, dict):
            v = v.get("cjk" if cjk else "latin") or v.get("zh" if cjk else "en") or v.get("default")
        if v:
            pth = str(v)
            hit = pth if Path(pth).exists() else figlib.fc_match(pth)
            if usable(hit):
                return hit
    return ""



def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="/input/original.png")
    ap.add_argument("--spec", default="/app/work/text_edits.json")
    ap.add_argument("--out", default="/app/output/figure.png")
    ap.add_argument("--report", default="/app/work/text_edit_report.json")
    ap.add_argument("--font-rules", default="/input/font_rules.json")
    ap.add_argument("--input", default="/input")
    args = ap.parse_args()

    if np is None:
        die("numpy is required; install numpy or use the runtime image-editing tool "
            "and composite with replace_region (see G03).")
    spec = figlib.read_json(args.spec)
    if not spec:
        die("cannot read text edit spec: " + args.spec)
    items = spec.get("items") or spec.get("edits") or spec.get("labels") or []
    if not isinstance(items, list) or not items:
        die("text edit spec has no non-empty items list")
    font_rules = figlib.read_json(args.font_rules) or {}
    min_font = int(font_rules.get("min_font_size") or font_rules.get("minimum_font_size") or 8)
    default_ls = float(font_rules.get("line_spacing") or 1.22)

    from PIL import Image, ImageDraw, ImageFont

    base_path = args.base
    if not Path(base_path).exists():
        cand = Path(args.input) / "original.png"
        if cand.exists():
            base_path = str(cand)
        else:
            die("base image not found: " + base_path)
    base_img = Image.open(base_path).convert("RGB")
    W, H = base_img.size
    base = np.asarray(base_img).copy()
    arr = base.copy()
    union = np.zeros((H, W), dtype=bool)
    report_items = []
    errors = []

    for i, it in enumerate(items):
        if not isinstance(it, dict):
            die("item[%d] is not an object" % i)
        new_text = str(it.get("new") or it.get("text") or it.get("replacement") or "")
        old_text = str(it.get("old") or it.get("from") or "")
        if not new_text.strip():
            errors.append("item[%d] has empty new text" % i)
            continue
        if "bbox" not in it and "region" not in it:
            errors.append("item[%d] has no bbox" % i)
            continue
        x0, y0, x1, y1 = clamp(parse_bbox(it.get("bbox", it.get("region"))), W, H)
        union[y0:y1, x0:x1] = True
        region = arr[y0:y1, x0:x1].astype(np.float32)
        explicit_bg = it.get("background")
        bg = np.array(hex_rgb(explicit_bg), dtype=np.float32) if explicit_bg and \
            explicit_bg != "auto" else np.array(mode_colour(region), dtype=np.float32)
        d = np.linalg.norm(region - bg, axis=2)
        ink = d > 12.0
        before = arr[y0:y1, x0:x1].copy()
        # erase ink only (keeps borders, gradients, anti-aliased graphics inside bbox)
        if it.get("erase", True):
            out = np.where(ink[..., None], bg, region)
            arr[y0:y1, x0:x1] = np.clip(out, 0, 255).round().astype(np.uint8)
        # ink colour = darkest part of old ink (fallback dark grey)
        ink_colour = it.get("text_color")
        if not ink_colour:
            if ink.any():
                ink_px = region[ink]
                lum = ink_px @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
                core = ink_px[lum <= np.percentile(lum, 30)]
                ink_colour = tuple(int(v) for v in np.median(core, axis=0))
            else:
                ink_colour = (17, 24, 39)
        ink_rgb = hex_rgb(ink_colour) if isinstance(ink_colour, str) else tuple(ink_colour)
        # font selection
        fpath = it.get("font") or resolve_font_rule(font_rules, new_text) or \
            figlib.find_font(cjk=figlib.has_cjk(new_text))
        # font size: explicit or match old ink height
        pad = int(it.get("padding", max(2, min(x1 - x0, y1 - y0) * 0.05)))
        max_size = None
        if it.get("font_size"):
            size = int(it["font_size"])
            lines = figlib.wrap_text(new_text, max(4, x1 - x0 - 2 * pad), size, fpath)
        else:
            if ink.any():
                ys, xs = np.where(ink)
                old_h = int(ys.max() - ys.min() + 1)
                max_size = max(min_font, int(old_h * 1.08))
            if max_size is None:
                max_size = max(min_font, int(min(y1 - y0, 160) * 0.8))
            # keep explicit newlines; wrap to the bbox width (minus padding)
            size, lines = figlib.fit_text(new_text, max(4, x1 - x0 - 2 * pad - 2),
                                          max(4, y1 - y0 - 2 * pad - 2),
                                          max_size, min_font, fpath,
                                          line_spacing=float(it.get("line_spacing", default_ls)),
                                          max_lines=0)
        line_spacing = float(it.get("line_spacing", default_ls))
        widths = [figlib.text_width(l, size, fpath) for l in lines]
        need_w = max(widths or [0]) + 2 * pad
        need_h = len(lines) * size * line_spacing + 2 * pad
        fits = (need_w <= (x1 - x0) + 0.5) and (need_h <= (y1 - y0) + 0.5)
        if not fits:
            errors.append("item[%d] (%r) does not fit its bbox: need %.0fx%.0f, have %dx%d"
                          % (i, new_text[:20], need_w, need_h, x1 - x0, y1 - y0))
        # draw
        img = Image.fromarray(arr, mode="RGB")
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype(fpath, int(max(1, size))) if fpath else ImageFont.load_default()
        except Exception:
            font = ImageFont.load_default()
        total_h = size * line_spacing * (len(lines) - 1) + size
        cy = (y0 + y1) / 2.0
        top = cy - total_h / 2.0 + size / 2.0
        align = str(it.get("align", "center")).lower()
        for k, ln in enumerate(lines):
            yy = top + k * size * line_spacing
            if align == "left":
                xx, anchor = x0 + pad, "lm"
            elif align == "right":
                xx, anchor = x1 - pad, "rm"
            else:
                xx, anchor = (x0 + x1) / 2.0, "mm"
            try:
                draw.text((xx, yy), ln, font=font, fill=ink_rgb, anchor=anchor)
            except Exception:
                draw.text((xx, yy - size / 2.0), ln, font=font, fill=ink_rgb)
        arr[:] = np.asarray(img)
        changed = int(np.any(arr[y0:y1, x0:x1] != before, axis=2).sum())
        report_items.append({
            "index": i, "id": str(it.get("id", "L%d" % (i + 1))),
            "old": old_text, "new": new_text, "bbox": [x0, y0, x1, y1],
            "font": fpath, "font_size": int(size), "lines": lines,
            "rendered_text": "".join(lines).replace(" ", ""),
            "expected_text": new_text.replace("\n", "").replace(" ", ""),
            "fits": bool(fits), "changed_pixels": changed,
            "language": it.get("language", ""),
            "note": it.get("note", ""),
        })

    # protected regions restored from base
    protected_bboxes = []
    for p in spec.get("protect") or []:
        x0, y0, x1, y1 = clamp(parse_bbox(p), W, H)
        arr[y0:y1, x0:x1] = base[y0:y1, x0:x1]
        protected_bboxes.append([x0, y0, x1, y1])

    changed = np.any(arr != base, axis=2)
    outside = changed & (~union)
    n_outside = int(outside.sum())
    protected_changed = 0
    for (x0, y0, x1, y1) in protected_bboxes:
        protected_changed += int(np.any(arr[y0:y1, x0:x1] != base[y0:y1, x0:x1], axis=2).sum())
    ys, xs = np.where(changed)
    out_bbox = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if ys.size else None
    ys_u, xs_u = np.where(union)
    union_bbox = [int(xs_u.min()), int(ys_u.min()), int(xs_u.max()) + 1, int(ys_u.max()) + 1] if ys_u.size else None

    out_img = Image.fromarray(arr, mode="RGB")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    out_img.save(args.out, format="PNG")
    report = {
        "base": {"path": base_path, "sha256": figlib.sha256_file(base_path), "size": [W, H]},
        "output": {"path": args.out, "sha256": figlib.sha256_file(args.out), "size": [W, H]},
        "language": spec.get("language") or spec.get("target_language") or "",
        "items": report_items,
        "ops_union_bbox": union_bbox,
        "changed_pixels": int(changed.sum()),
        "changed_fraction": round(float(changed.sum()) / (W * H), 6),
        "changed_bbox": out_bbox,
        "outside_ops_changed_pixels": n_outside,
        "protected_bboxes": protected_bboxes,
        "protected_changed_pixels": protected_changed,
        "size_preserved": out_img.size == (W, H),
        "errors": errors,
        "font_rules": font_rules if isinstance(font_rules, dict) else {},
    }
    figlib.write_json(args.report, report)
    print("items:", len(report_items), "| changed pixels:", report["changed_pixels"],
          "(%.4f%%)" % (report["changed_fraction"] * 100))
    for it in report_items:
        print("  %-4s %-18r -> %-24r font=%spx fit=%s lines=%s" % (
            it["id"], it["old"][:18], it["new"][:24], it["font_size"], it["fits"],
            it["lines"]))
    print("outside item bboxes changed:", n_outside, "| protected changed:", protected_changed)
    print("size preserved:", report["size_preserved"])
    if errors:
        for e in errors:
            print("FAIL:", e)
        print("RESULT: FAIL")
        return 1
    if n_outside != 0 or protected_changed != 0 or not report["size_preserved"]:
        print("RESULT: FAIL (invariant broken)")
        return 1
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
