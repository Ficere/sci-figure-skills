#!/usr/bin/env python3
"""inspect_image.py - deterministic facts about an image (no guessing).

Usage:
  python3 /skills/weekly-skill/scripts/inspect_image.py \
      --image /input/original.png [--ocr] [--diff-with /input/current.png] \
      [--out /app/work/image_report.json]

Prints size/mode, background colour, dominant palette, and (if requested)
OCR tokens when pytesseract+tesseract are available.  Use it to derive the
canvas aspect, style colours and to double-check text labels.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figlib  # noqa: E402


def colour_name(rgb):
    return "#%02X%02X%02X" % rgb


def inspect(path, do_ocr=False):
    from PIL import Image
    img = Image.open(path)
    rep = {"path": str(path), "format": img.format, "size": list(img.size),
           "mode": img.mode, "bytes": Path(path).stat().st_size}
    rgb = img.convert("RGB")
    w, h = rgb.size
    # background = most common colour of the border ring
    border = []
    step = max(1, min(w, h) // 200)
    for x in range(0, w, step):
        border.append(rgb.getpixel((x, 0)))
        border.append(rgb.getpixel((x, h - 1)))
    for y in range(0, h, step):
        border.append(rgb.getpixel((0, y)))
        border.append(rgb.getpixel((w - 1, y)))
    counts = {}
    for c in border:
        counts[c] = counts.get(c, 0) + 1
    bg = max(counts.items(), key=lambda kv: kv[1])[0] if counts else (255, 255, 255)
    rep["background_rgb"] = list(bg)
    rep["background_hex"] = colour_name(bg)
    small = rgb.resize((160, int(160 * h / max(w, 1))))
    q = small.quantize(colors=8, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()
    cnt = q.getcolors()
    dom = []
    if cnt:
        for n, idx in sorted(cnt, reverse=True):
            rgbv = tuple(pal[idx * 3: idx * 3 + 3]) if pal and len(pal) >= idx * 3 + 3 else (0, 0, 0)
            dom.append({"hex": colour_name(rgbv), "share": round(n / (small.size[0] * small.size[1]), 3)})
    rep["dominant_colours"] = dom
    rep["aspect"] = round(w / float(h), 3)
    rep["orientation"] = "portrait" if h > w else ("landscape" if w > h else "square")
    if do_ocr:
        rep["ocr"] = ocr(path)
    return rep


def ocr(path):
    tokens = []
    try:
        import pytesseract
        from PIL import Image
        data = pytesseract.image_to_data(Image.open(path), output_type=pytesseract.Output.DICT,
                                         lang="eng+chi_sim")
        for i, text in enumerate(data.get("text", [])):
            t = (text or "").strip()
            if not t:
                continue
            tokens.append({"text": t, "conf": data["conf"][i],
                           "bbox": [data["left"][i], data["top"][i],
                                    data["left"][i] + data["width"][i],
                                    data["top"][i] + data["height"][i]]})
        return {"engine": "pytesseract", "tokens": tokens}
    except Exception as exc:
        try:
            import subprocess
            out = subprocess.run(["tesseract", str(path), "stdout", "-l", "eng+chi_sim",
                                  "tsv"], capture_output=True, text=True, timeout=120)
            if out.returncode == 0:
                lines = out.stdout.splitlines()
                hdr = lines[0].split("\t") if lines else []
                for ln in lines[1:]:
                    parts = ln.split("\t")
                    if len(parts) < len(hdr):
                        continue
                    d = dict(zip(hdr, parts))
                    t = (d.get("text") or "").strip()
                    if not t:
                        continue
                    tokens.append({"text": t, "conf": float(d.get("conf", -1) or -1),
                                   "bbox": [int(d["left"]), int(d["top"]),
                                            int(d["left"]) + int(d["width"]),
                                            int(d["top"]) + int(d["height"])]})
                return {"engine": "tesseract-cli", "tokens": tokens}
        except Exception:
            pass
        return {"engine": "", "tokens": [], "error": str(exc)[:200]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--ocr", action="store_true")
    ap.add_argument("--diff-with", default="")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    rep = inspect(args.image, do_ocr=args.ocr)
    if args.diff_with:
        from PIL import Image, ImageChops
        a = Image.open(args.image).convert("RGB")
        b = Image.open(args.diff_with).convert("RGB")
        d = {"same_size": a.size == b.size}
        if a.size == b.size:
            diff = ImageChops.difference(a, b)
            bbox = diff.getbbox()
            hist = diff.convert("L").histogram()
            total = a.size[0] * a.size[1]
            changed = total - hist[0]
            d.update({"changed_pixels": changed, "changed_fraction": round(changed / total, 5),
                      "bbox": list(bbox) if bbox else None})
        rep["diff"] = d
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    if args.out:
        figlib.write_json(args.out, rep)
    return 0


if __name__ == "__main__":
    sys.exit(main())
