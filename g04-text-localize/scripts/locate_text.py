#!/usr/bin/env python3
"""locate_text.py (G04) - OCR helper to find candidate bboxes for labels.

Usage:
  python3 /skills/weekly-skill/scripts/locate_text.py --image /input/original.png \
      --labels "MAPs;MMPs;TFEE" [--labels-file /app/work/labels.txt] \
      [--out /app/work/ocr_labels.json]

Requires an OCR backend (pytesseract or the tesseract CLI with chi_sim+eng).
If none is installed the script says so and writes no OCR guesses - use your
own image-reading ability or the positions given in the case input instead.
Matching is exact (case-sensitive) after whitespace normalisation; multi-word
labels are also matched as runs of adjacent OCR tokens on the same line.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inspect_image  # noqa: E402
import figlib  # noqa: E402


def norm(s):
    return "".join(str(s).split()).strip()


def tokens_to_lines(tokens):
    lines = {}
    for t in tokens:
        txt = (t.get("text") or "").strip()
        if not txt:
            continue
        x0, y0, x1, y1 = t["bbox"]
        key = (round(y0 / 12.0),)
        lines.setdefault(key, []).append((x0, y0, x1, y1, txt))
    out = []
    for key in sorted(lines):
        toks = sorted(lines[key], key=lambda z: z[0])
        out.append(toks)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", default="/input/original.png")
    ap.add_argument("--labels", default="")
    ap.add_argument("--labels-file", default="")
    ap.add_argument("--out", default="/app/work/ocr_labels.json")
    args = ap.parse_args()

    labels = [s.strip() for s in args.labels.split(";") if s.strip()]
    if args.labels_file and Path(args.labels_file).exists():
        labels += [ln.strip() for ln in
                   Path(args.labels_file).read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not labels:
        print("no labels given (--labels 'A;B' or --labels-file)")
        return 2
    ocr = inspect_image.ocr(args.image)
    if not ocr.get("tokens"):
        print("No OCR engine/tokens available:", ocr.get("error", "unknown"))
        print("Use your own vision/image-reading ability to read the labels and their bboxes.")
        figlib.write_json(args.out, {"engine": ocr.get("engine", ""), "available": False,
                                     "labels": {}, "note": "OCR unavailable"})
        return 3
    tokens = ocr["tokens"]
    lines = tokens_to_lines(tokens)
    wanted = {norm(l): l for l in labels}
    found = {l: [] for l in labels}
    # single-token matches
    for t in tokens:
        n = norm(t.get("text", ""))
        if n in wanted:
            found[wanted[n]].append({"bbox": t["bbox"], "conf": t.get("conf"),
                                     "match": "single"})
    # multi-token runs on the same line
    for toks in lines:
        for i in range(len(toks)):
            acc = ""
            for j in range(i, min(len(toks), i + 6)):
                acc += norm(toks[j][4])
                if acc in wanted:
                    x0 = min(t[0] for t in toks[i:j + 1])
                    y0 = min(t[1] for t in toks[i:j + 1])
                    x1 = max(t[2] for t in toks[i:j + 1])
                    y1 = max(t[3] for t in toks[i:j + 1])
                    found[wanted[acc]].append({"bbox": [x0, y0, x1, y1],
                                               "conf": min(t[5] if len(t) > 5 else -1
                                                           for t in toks[i:j + 1]),
                                               "match": "run"})
                    break
    out = {"engine": ocr.get("engine"), "available": True, "labels": found,
           "tokens": tokens}
    figlib.write_json(args.out, out)
    for l in labels:
        print("%-30s %s" % (l, [f["bbox"] for f in found[l]] or "(not found)"))
    print("wrote", args.out, "| tokens:", len(tokens))
    return 0


if __name__ == "__main__":
    sys.exit(main())
