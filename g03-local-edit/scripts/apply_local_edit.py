#!/usr/bin/env python3
"""apply_local_edit.py (G03) - pixel-guarded local edits on a chosen base image.

Usage:
  python3 /skills/weekly-skill/scripts/apply_local_edit.py \
      --base /input/reference.png --spec /app/work/edit_spec.json \
      --out /app/output/figure.png --report /app/work/edit_report.json

Guarantee: every pixel outside the union of the op bboxes stays bit-identical
to the chosen base image.  Protected boxes are restored from the base after all
ops.  Ops (all coordinates are pixels in the BASE image, [x0,y0,x1,y1] or
{"x","y","w","h"}):

  recolor        change colour of an object inside bbox
                 optional: mode=not_background|color|all, target_color, background,
                 tolerance, preserve_shading (default true), mask (file)
  text           erase old text inside bbox and draw new text
                 fields: text, font_size?, font?, text_color?, background?,
                 align=center|left|right, line_spacing?
  box            fill bbox with colour
  paste          paste an asset (replacement image) into bbox
                 fields: asset (path), fit=contain|cover, feather
  replace_region overlay a generated/edited image into bbox (or mask)
                 fields: image (path), mask?, feather
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figlib  # noqa: E402

try:
    import numpy as np
except Exception:  # pragma: no cover
    np = None


def die(msg, code=2):
    print("ERROR:", msg, file=sys.stderr)
    sys.exit(code)


def parse_region(r):
    if isinstance(r, dict):
        if "bbox" in r:
            return parse_region(r["bbox"])
        if all(k in r for k in ("x", "y", "w", "h")):
            x, y, w, h = int(r["x"]), int(r["y"]), int(r["w"]), int(r["h"])
            return x, y, x + w, y + h
        if all(k in r for k in ("x0", "y0", "x1", "y1")):
            return int(r["x0"]), int(r["y0"]), int(r["x1"]), int(r["y1"])
        if "region" in r:
            return parse_region(r["region"])
    if isinstance(r, (list, tuple)) and len(r) == 4:
        return tuple(int(v) for v in r)
    die("bad region: %r" % (r,))


def clamp_region(region, W, H):
    x0, y0, x1, y1 = region
    x0, x1 = sorted((max(0, x0), min(W, x1)))
    y0, y1 = sorted((max(0, y0), min(H, y1)))
    if x1 <= x0 or y1 <= y0:
        die("empty region after clamping: %r in %dx%d" % (region, W, H))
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


def mode_colour(region_arr, quant=16):
    """Most common colour of an (h,w,3) array, robust to anti-aliasing."""
    flat = region_arr.reshape(-1, 3).astype(np.int32)
    q = (flat // quant) * quant + quant // 2
    uniq, idx, counts = np.unique(q, axis=0, return_inverse=True, return_counts=True)
    top = int(np.argmax(counts))
    sel = flat[idx == top]
    if sel.size == 0:
        return (255, 255, 255)
    med = np.median(sel, axis=0)
    return tuple(int(v) for v in med)


def border_bg(region_arr):
    h, w = region_arr.shape[:2]
    if h < 3 or w < 3:
        return mode_colour(region_arr)
    border = np.concatenate([
        region_arr[0, :, :].reshape(-1, 3), region_arr[-1, :, :].reshape(-1, 3),
        region_arr[:, 0, :].reshape(-1, 3), region_arr[:, -1, :].reshape(-1, 3)])
    return mode_colour(border)


def load_mask(path, W, H):
    from PIL import Image
    m = Image.open(path).convert("L")
    if m.size != (W, H):
        m = m.resize((W, H))
    return np.asarray(m).astype(np.float32) / 255.0


def resolve_asset(path, inp):
    p = Path(path)
    if p.is_absolute() and p.exists():
        return str(p)
    for cand in (Path(inp) / path, Path("/app/work") / path, Path(path)):
        if cand.exists():
            return str(cand)
    die("asset/image not found: %s" % path)


def op_recolor(arr, op, base, W, H, inp):
    x0, y0, x1, y1 = clamp_region(parse_region(op.get("bbox", op.get("region"))), W, H)
    region = arr[y0:y1, x0:x1].astype(np.float32)
    new_rgb = np.array(hex_rgb(op.get("new_color") or op.get("color")), dtype=np.float32)
    tol = float(op.get("tolerance", 28))
    sel = np.ones(region.shape[:2], dtype=bool)
    if op.get("mask"):
        sel &= load_mask(resolve_asset(op["mask"], inp), W, H)[y0:y1, x0:x1] > 0.5
    mode = str(op.get("mode", "not_background")).lower()
    explicit_bg = op.get("background")
    bg = np.array(hex_rgb(explicit_bg), dtype=np.float32) if explicit_bg else \
        np.array(border_bg(region), dtype=np.float32)
    if mode in ("color", "target", "from_color"):
        tc = np.array(hex_rgb(op.get("target_color") or op.get("from_color")), dtype=np.float32)
        d = np.linalg.norm(region - tc, axis=2)
        sel &= d <= tol
    elif mode == "all":
        pass
    else:  # not_background
        d = np.linalg.norm(region - bg, axis=2)
        sel &= d > tol
    if not sel.any():
        print("WARN: recolor selected no pixels in %r" % (op.get("bbox"),))
        return
    shading = op.get("preserve_shading", True)
    if shading:
        diff = region - bg
        d = np.linalg.norm(diff, axis=2)
        dsel = d[sel]
        thr = float(np.percentile(dsel, 65)) if dsel.size else 0.0
        strong = region[sel & (d >= thr)]
        src = strong.mean(axis=0) if strong.size else new_rgb
        vec = src - bg
        denom = float(np.dot(vec, vec)) or 1.0
        alpha = np.clip(((region - bg) @ vec) / denom, 0.0, 1.0)
        out = bg + alpha[..., None] * (new_rgb - bg)
        out = np.where(sel[..., None], out, region)
    else:
        out = np.where(sel[..., None], new_rgb, region)
    arr[y0:y1, x0:x1] = np.clip(out, 0, 255).round().astype(np.uint8)


def text_style(op, arr, region, bg, ink, max_size=None):
    from PIL import ImageFont
    text = str(op.get("text", ""))
    x0, y0, x1, y1 = region
    bw, bh = x1 - x0, y1 - y0
    pad = int(op.get("padding", max(2, min(bw, bh) * 0.06)))
    cjk = figlib.has_cjk(text)
    fpath = op.get("font") or figlib.find_font(cjk=cjk)
    if fpath and not Path(fpath).exists():
        fpath = figlib.find_font(cjk=cjk)
    align = str(op.get("align", "center")).lower()
    line_spacing = float(op.get("line_spacing", 1.22))
    fs = op.get("font_size")
    if fs:
        size = int(fs)
        lines = figlib.wrap_text(text, bw - 2 * pad, size, fpath)
    else:
        cap = max_size if max_size else min(bh * 0.8, 200)
        size, lines = figlib.fit_text(text, max(4, bw - 2 * pad), max(4, bh - 2 * pad),
                                      max(8, int(cap)), 8, fpath,
                                      line_spacing=line_spacing, max_lines=0)
    return text, fpath, size, lines, align, line_spacing, pad


def draw_text_block(img, region, text, fpath, size, lines, text_color, align, line_spacing,
                    bg_rgb=None):
    from PIL import ImageDraw, ImageFont
    x0, y0, x1, y1 = region
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(fpath, int(max(1, size))) if fpath else ImageFont.load_default()
    except Exception:
        font = ImageFont.load_default()
    total_h = size * line_spacing * (len(lines) - 1) + size
    cy = (y0 + y1) / 2.0
    top = cy - total_h / 2.0 + size / 2.0
    for i, ln in enumerate(lines):
        y = top + i * size * line_spacing
        if align == "left":
            x, anchor = x0 + (x1 - x0) * 0.06, "lm"
        elif align == "right":
            x, anchor = x1 - (x1 - x0) * 0.06, "rm"
        else:
            x, anchor = (x0 + x1) / 2.0, "mm"
        try:
            draw.text((x, y), ln, font=font, fill=text_color, anchor=anchor)
        except Exception:
            draw.text((x, y - size / 2.0), ln, font=font, fill=text_color)


def op_text(arr, op, base, W, H, inp):
    from PIL import Image
    x0, y0, x1, y1 = clamp_region(parse_region(op.get("bbox", op.get("region"))), W, H)
    region = arr[y0:y1, x0:x1].astype(np.float32)
    explicit_bg = op.get("background")
    bg = np.array(hex_rgb(explicit_bg), dtype=np.float32) if explicit_bg and \
        explicit_bg != "auto" else np.array(mode_colour(region), dtype=np.float32)
    d = np.linalg.norm(region - bg, axis=2)
    ink = d > 12.0
    if op.get("erase", True):
        # remove only ink pixels so box borders/gradients inside bbox survive
        out = np.where(ink[..., None], bg, region)
        arr[y0:y1, x0:x1] = np.clip(out, 0, 255).round().astype(np.uint8)
    # match the replaced label's visual scale: cap new font size by the old ink height
    max_size = None
    if ink.any() and not op.get("font_size"):
        ys, xs = np.where(ink)
        old_ink_h = int(ys.max() - ys.min() + 1)
        old_ink_w = int(xs.max() - xs.min() + 1)
        if old_ink_h >= 6:
            max_size = int(max(old_ink_h * 1.08, min(old_ink_h * 1.08, old_ink_w * 0.45)))
    ink_colour = op.get("text_color")
    if not ink_colour:
        if ink.any():
            ink_px = region[ink]
            # darkest 30% of ink pixels = core stroke colour
            lum = ink_px @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
            core = ink_px[lum <= np.percentile(lum, 30)]
            ink_colour = tuple(int(v) for v in np.median(core, axis=0))
        else:
            ink_colour = (17, 24, 39)
    text, fpath, size, lines, align, line_spacing, pad = text_style(
        op, arr, (x0, y0, x1, y1), bg, ink_colour, max_size=max_size)
    img = Image.fromarray(arr, mode="RGB")
    draw_text_block(img, (x0, y0, x1, y1), text, fpath, size, lines, ink_colour, align,
                    line_spacing, bg)
    arr[:] = np.asarray(img)


def op_box(arr, op, base, W, H, inp):
    x0, y0, x1, y1 = clamp_region(parse_region(op.get("bbox", op.get("region"))), W, H)
    region = arr[y0:y1, x0:x1].astype(np.float32)
    colour = op.get("fill") or op.get("color")
    rgb = hex_rgb(colour) if colour else mode_colour(region)
    arr[y0:y1, x0:x1] = np.array(rgb, dtype=np.uint8)


def _feather_mask(w, h, feather):
    if feather <= 0:
        return np.ones((h, w), dtype=np.float32)
    from PIL import Image
    m = Image.new("L", (w, h), 0)
    px = m.load()
    f = max(1, int(feather))
    for y in range(h):
        for x in range(w):
            d = min(x, y, w - 1 - x, h - 1 - y)
            px[x, y] = int(255 * min(1.0, max(0.0, (d + 1) / float(f))))
    return np.asarray(m).astype(np.float32) / 255.0


def _blend_region(arr, base, region, new_img, alpha):
    """alpha: either full-size (H,W) float array or local region mask."""
    from PIL import Image
    x0, y0, x1, y1 = region
    w, h = x1 - x0, y1 - y0
    new = new_img.convert("RGB").resize((w, h), Image.LANCZOS)
    new_arr = np.asarray(new).astype(np.float32)
    cur = arr[y0:y1, x0:x1].astype(np.float32)
    if alpha is None:
        a = np.ones((h, w), dtype=np.float32)
    elif alpha.shape == (h, w):
        a = alpha
    else:
        a = alpha[y0:y1, x0:x1]
    out = cur * (1 - a[..., None]) + new_arr * a[..., None]
    arr[y0:y1, x0:x1] = np.clip(out, 0, 255).round().astype(np.uint8)


def op_paste(arr, op, base, W, H, inp):
    from PIL import Image
    region = clamp_region(parse_region(op.get("bbox", op.get("region"))), W, H)
    x0, y0, x1, y1 = region
    asset = resolve_asset(op.get("asset") or op.get("image"), inp)
    img = Image.open(asset)
    fit = str(op.get("fit", "contain")).lower()
    w, h = x1 - x0, y1 - y0
    if fit == "cover":
        scale = max(w / img.size[0], h / img.size[1])
        nw, nh = int(math.ceil(img.size[0] * scale)), int(math.ceil(img.size[1] * scale))
        img2 = img.resize((nw, nh), Image.LANCZOS)
        left, top = (nw - w) // 2, (nh - h) // 2
        img2 = img2.crop((left, top, left + w, top + h))
        _blend_region(arr, base, region, img2, None if op.get("feather", 0) <= 0
                      else _feather_mask(w, h, op.get("feather", 0)))
    else:
        fill = op.get("fill") or op.get("background") or "#FFFFFF"
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
        else:
            img = img.convert("RGB")
        scale = min(w / img.size[0], h / img.size[1])
        nw, nh = max(1, int(round(img.size[0] * scale))), max(1, int(round(img.size[1] * scale)))
        img_s = img.resize((nw, nh), Image.LANCZOS)
        canvas = Image.new("RGB", (w, h), hex_rgb(fill))
        ox, oy = (w - nw) // 2, (h - nh) // 2
        if img_s.mode == "RGBA":
            canvas.paste(img_s, (ox, oy), img_s)
        else:
            canvas.paste(img_s, (ox, oy))
        fe = op.get("feather", 0)
        _blend_region(arr, base, region, canvas, None if fe <= 0 else _feather_mask(w, h, fe))


def op_replace_region(arr, op, base, W, H, inp):
    from PIL import Image
    image_path = resolve_asset(op.get("image") or op.get("asset"), inp)
    img = Image.open(image_path)
    mask_path = op.get("mask")
    feather = float(op.get("feather", 0))
    if mask_path:
        alpha = load_mask(resolve_asset(mask_path, inp), W, H)
        if feather > 0:
            try:
                from PIL import ImageFilter
                m = Image.fromarray((alpha * 255).astype(np.uint8)).filter(
                    ImageFilter.GaussianBlur(radius=feather))
                alpha = np.asarray(m).astype(np.float32) / 255.0
            except Exception:
                pass
        # overlay onto the region covering the whole mask bbox
        ys, xs = np.where(alpha > 0.001)
        if ys.size == 0:
            print("WARN: replace_region mask is empty")
            return
        region = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
        _blend_region(arr, base, region, img, alpha)
    else:
        region = clamp_region(parse_region(op.get("bbox", op.get("region"))), W, H)
        w, h = region[2] - region[0], region[3] - region[1]
        a = None if feather <= 0 else _feather_mask(w, h, feather)
        _blend_region(arr, base, region, img, a)


OPS = {"recolor": op_recolor, "text": op_text, "box": op_box, "paste": op_paste,
       "replace_region": op_replace_region, "overlay": op_replace_region}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="")
    ap.add_argument("--spec", default="/app/work/edit_spec.json")
    ap.add_argument("--out", default="/app/output/figure.png")
    ap.add_argument("--report", default="/app/work/edit_report.json")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input", default="/input")
    args = ap.parse_args()

    if np is None:
        die("numpy is required for pixel-guarded local edits; install numpy or use the "
            "runtime image-provided editing tool and pass a generated region to "
            "replace_region ops.")
    spec = figlib.read_json(args.spec)
    if not spec:
        die("cannot read edit spec: " + args.spec)
    ops = spec.get("ops") or spec.get("edits") or spec.get("operations")
    if not isinstance(ops, list) or not ops:
        die("edit spec has no non-empty ops/edits list")

    base_path = args.base
    versions = figlib.read_json(Path(args.work) / "versions_report.json") or {}
    if not base_path and (versions.get("base") or {}).get("file"):
        base_path = str(Path(args.input) / versions["base"]["file"])
    if not base_path or not Path(base_path).exists():
        die("base image not found; pass --base or run resolve_versions.py first")

    from PIL import Image
    base_img = Image.open(base_path).convert("RGB")
    W, H = base_img.size
    base = np.asarray(base_img).copy()
    arr = base.copy()
    applied = []
    union = np.zeros((H, W), dtype=bool)
    for i, op in enumerate(ops):
        if not isinstance(op, dict):
            die("op[%d] is not an object" % i)
        typ = str(op.get("type", "")).lower()
        if typ not in OPS:
            die("op[%d] has unknown type %r (known: %s)" % (i, typ, sorted(OPS)))
        region = None
        if typ in ("recolor", "text", "box", "paste"):
            region = clamp_region(parse_region(op.get("bbox", op.get("region"))), W, H)
            union[region[1]:region[3], region[0]:region[2]] = True
        elif typ in ("replace_region", "overlay"):
            if op.get("mask"):
                mask = load_mask(resolve_asset(op["mask"], args.input), W, H)
                union |= mask > 0.001
            else:
                region = clamp_region(parse_region(op.get("bbox", op.get("region"))), W, H)
                union[region[1]:region[3], region[0]:region[2]] = True
        try:
            OPS[typ](arr, op, base, W, H, args.input)
        except SystemExit:
            raise
        except Exception as exc:
            die("op[%d] (%s) failed: %s" % (i, typ, exc))
        applied.append({"index": i, "type": typ, "bbox": list(region) if region else None,
                        "summary": {k: op[k] for k in ("text", "new_color", "asset", "image",
                                                       "fit", "mode") if k in op}})

    # protect: restore protected regions from base after all ops
    protected_bboxes = []
    for p in spec.get("protect") or []:
        x0, y0, x1, y1 = clamp_region(parse_region(p), W, H)
        arr[y0:y1, x0:x1] = base[y0:y1, x0:x1]
        protected_bboxes.append([x0, y0, x1, y1])

    # ---- hard invariants ----
    ys_u, xs_u = np.where(union)
    union_bbox = ([int(xs_u.min()), int(ys_u.min()), int(xs_u.max()) + 1,
                   int(ys_u.max()) + 1] if ys_u.size else None)
    protected_changed = 0
    for (x0, y0, x1, y1) in protected_bboxes:
        protected_changed += int(np.any(arr[y0:y1, x0:x1] != base[y0:y1, x0:x1], axis=2).sum())
    changed = np.any(arr != base, axis=2)
    outside = changed & (~union)
    n_outside = int(outside.sum())
    out_bbox = None
    ys, xs = np.where(changed)
    if ys.size:
        out_bbox = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]

    out_img = Image.fromarray(arr, mode="RGB")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    out_img.save(args.out, format="PNG")

    report = {
        "base": {"path": base_path, "sha256": figlib.sha256_file(base_path), "size": [W, H]},
        "output": {"path": args.out, "sha256": figlib.sha256_file(args.out), "size": [W, H]},
        "ops_applied": applied,
        "changed_pixels": int(changed.sum()),
        "changed_fraction": round(float(changed.sum()) / (W * H), 6),
        "changed_bbox": out_bbox,
        "outside_ops_changed_pixels": n_outside,
        "ops_union_bbox": union_bbox,
        "size_preserved": out_img.size == (W, H),
        "protected_bboxes": protected_bboxes,
        "protected_changed_pixels": protected_changed,
    }
    figlib.write_json(args.report, report)
    print("base:", base_path, "->", args.out)
    print("ops:", len(applied), "| changed pixels:", report["changed_pixels"],
          "(%.4f%%)" % (report["changed_fraction"] * 100))
    print("changed bbox:", out_bbox)
    print("pixels changed OUTSIDE op bboxes:", n_outside,
          "| protected changed:", protected_changed)
    print("size preserved:", report["size_preserved"])
    print("wrote", args.report)
    if n_outside != 0 or not report["size_preserved"]:
        print("RESULT: FAIL (invariant broken)")
        return 1
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
