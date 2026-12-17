#!/usr/bin/env python3
"""make_before_after.py (G03) - build a clear before/after comparison PNG.

Usage:
  python3 /skills/weekly-skill/scripts/make_before_after.py \
      --before /input/reference.png --after /app/output/figure.png \
      --out /app/output/before_after.png \
      [--title-before 修改前] [--title-after 修改后] [--caption "..."] \
      [--max-panel-height 1400] [--report /app/work/comparison_report.json]

Both panels are scaled to a common height; labels are drawn in a header band
and the caption (if any) goes under the panels.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figlib  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", required=True)
    ap.add_argument("--after", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--title-before", default="修改前 / Before")
    ap.add_argument("--title-after", default="修改后 / After")
    ap.add_argument("--caption", default="")
    ap.add_argument("--max-panel-height", type=int, default=1400)
    ap.add_argument("--report", default="")
    args = ap.parse_args()

    from PIL import Image, ImageDraw, ImageFont

    cjk_font = figlib.find_font(cjk=True)
    text = args.title_before + args.title_after + args.caption
    if figlib.has_cjk(text) and not cjk_font:
        print("WARNING: no CJK font; comparison labels may show boxes", file=sys.stderr)
    fpath = cjk_font or figlib.find_font(cjk=False)

    def font(size):
        try:
            return ImageFont.truetype(fpath, int(size)) if fpath else ImageFont.load_default()
        except Exception:
            return ImageFont.load_default()

    b = Image.open(args.before).convert("RGB")
    a = Image.open(args.after).convert("RGB")
    common_h = int(min(args.max_panel_height, max(b.size[1], a.size[1])))
    scale = common_h / float(max(b.size[1], a.size[1]))
    b2 = b.resize((max(1, int(round(b.size[0] * scale))), common_h), Image.LANCZOS)
    a2 = a.resize((max(1, int(round(a.size[0] * scale))), common_h), Image.LANCZOS)

    margin = 34
    gap = 46
    header_h = 76
    title_size = 34
    cap_size = 26
    cap_lines = []
    if args.caption:
        cap_width = b2.size[0] + gap + a2.size[0]
        cap_lines = figlib.wrap_text(args.caption, cap_width, cap_size, fpath)
    cap_h = int(len(cap_lines) * cap_size * 1.35 + 18) if cap_lines else 0
    W = int(b2.size[0] + gap + a2.size[0] + 2 * margin)
    H = int(header_h + common_h + cap_h + 2 * margin)
    canvas = Image.new("RGB", (W, H), "#FFFFFF")
    draw = ImageDraw.Draw(canvas)

    # header
    f_label = font(title_size)
    y = margin + title_size * 0.6
    draw.text((margin + b2.size[0] / 2, y), args.title_before, font=f_label,
              fill="#111827", anchor="mm")
    draw.text((margin + b2.size[0] + gap + a2.size[0] / 2, y), args.title_after,
              font=f_label, fill="#111827", anchor="mm")
    # panels
    py = margin + header_h
    canvas.paste(b2, (margin, py))
    canvas.paste(a2, (margin + b2.size[0] + gap, py))
    for x0, w in ((margin, b2.size[0]), (margin + b2.size[0] + gap, a2.size[0])):
        draw.rectangle([x0 - 1, py - 1, x0 + w, py + common_h], outline="#CBD5E1", width=2)
    # caption
    if cap_lines:
        f_cap = font(cap_size)
        cy = py + common_h + 20 + cap_size * 0.6
        for ln in cap_lines:
            draw.text((W / 2, cy), ln, font=f_cap, fill="#374151", anchor="mm")
            cy += cap_size * 1.35

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    canvas.save(args.out, format="PNG")
    rep = {"before": args.before, "after": args.after, "out": args.out,
           "canvas_px": [W, H], "panels": [[b2.size[0], common_h], [a2.size[0], common_h]],
           "scale": round(scale, 4),
           "sha256": figlib.sha256_file(args.out)}
    if args.report:
        figlib.write_json(args.report, rep)
    print("wrote", args.out, "canvas=%dx%d" % (W, H), "panels=%sx%s, %sx%s" % (
        b2.size[0], common_h, a2.size[0], common_h))
    return 0


if __name__ == "__main__":
    sys.exit(main())
