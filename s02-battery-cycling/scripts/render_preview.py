#!/usr/bin/env python3
"""把本 Skill 生成的 SVG 近似渲染成 PNG 预览（Pillow 可选；缺失时返回 None）。

只支持本 Skill 使用的 SVG 元素：rect / line / path(M/L) / polygon / circle / text / g。
用于人工或视觉模型自检；不是提交内容，也不替代 SVG 本体（交付仍是矢量 SVG）。
"""
from __future__ import annotations

import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def _hex(color, default=(0, 0, 0)):
    if not color or color == "none":
        return None
    c = color.strip()
    if c.startswith("#"):
        if len(c) == 4:
            c = "#" + "".join(ch * 2 for ch in c[1:])
        try:
            return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
        except Exception:
            return default
    named = {"white": (255, 255, 255), "black": (0, 0, 0), "red": (255, 0, 0),
             "green": (0, 128, 0), "blue": (0, 0, 255), "gray": (128, 128, 128), "grey": (128, 128, 128)}
    return named.get(c.lower(), default)


def _font(size, bold=False):
    from PIL import ImageFont
    candidates = []
    if bold:
        candidates += ["/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                       "/Library/Fonts/Arial Bold.ttf",
                       "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
    candidates += ["/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
                   "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                   "/System/Library/Fonts/Helvetica.ttc", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"]
    for p in candidates:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, max(6, int(round(size))))
            except Exception:
                continue
    try:
        return ImageFont.load_default(size=int(round(size)))
    except Exception:
        return ImageFont.load_default()


def _num(v, default=0.0):
    try:
        return float(v)
    except Exception:
        return default


def render_svg_to_png(svg_path, png_path, scale=1.0):
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None
    try:
        tree = ET.parse(str(svg_path))
    except Exception:
        return None
    root = tree.getroot()
    def tag(el):
        return el.tag.split("}")[-1]
    w = _num(root.get("width"), 1600)
    h = _num(root.get("height"), 900)
    W, H = int(round(w * scale)), int(round(h * scale))
    img = Image.new("RGB", (max(1, W), max(1, H)), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    def parse_style(el):
        attrs = dict(el.attrib)
        style = attrs.get("style")
        if style:
            for part in style.split(";"):
                if ":" in part:
                    k, v = part.split(":", 1)
                    attrs[k.strip()] = v.strip()
        return attrs

    def walk(parent, tx=0.0, ty=0.0):
        for el in list(parent):
            t = tag(el)
            a = parse_style(el)
            if t in ("title", "desc", "defs", "metadata"):
                continue
            tr = a.get("transform", "")
            dx = dy = 0.0
            rot = None
            m = re.search(r"translate\(([-\d.]+)[ ,]+([-\d.]+)\)", tr)
            if m:
                dx, dy = float(m.group(1)), float(m.group(2))
            m = re.search(r"rotate\(([-\d.]+)(?:[ ,]+([-\d.]+)[ ,]+([-\d.]+))?\)", tr)
            if m:
                rot = (float(m.group(1)), float(m.group(2) or 0), float(m.group(3) or 0))
            ox, oy = tx + dx, ty + dy
            fill = _hex(a.get("fill", "none"))
            stroke = _hex(a.get("stroke", "none"))
            sw = max(1, int(round(_num(a.get("stroke-width"), 1) * scale)))
            if t == "rect":
                x, y = _num(a.get("x")) + ox, _num(a.get("y")) + oy
                rw, rh = _num(a.get("width")), _num(a.get("height"))
                box = [x * scale, y * scale, (x + rw) * scale, (y + rh) * scale]
                if fill:
                    draw.rectangle(box, fill=fill)
                if stroke:
                    draw.rectangle(box, outline=stroke, width=sw)
            elif t == "line":
                x1, y1 = (_num(a.get("x1")) + ox) * scale, (_num(a.get("y1")) + oy) * scale
                x2, y2 = (_num(a.get("x2")) + ox) * scale, (_num(a.get("y2")) + oy) * scale
                if stroke:
                    draw.line([x1, y1, x2, y2], fill=stroke, width=sw)
            elif t == "circle":
                cx, cy = (_num(a.get("cx")) + ox) * scale, (_num(a.get("cy")) + oy) * scale
                r = _num(a.get("r")) * scale
                if fill:
                    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill)
                if stroke:
                    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=stroke, width=sw)
            elif t == "polygon":
                pts = []
                for pair in a.get("points", "").split():
                    if "," in pair:
                        px, py = pair.split(",", 1)
                        pts.append(((float(px) + ox) * scale, (float(py) + oy) * scale))
                if pts:
                    if fill:
                        draw.polygon(pts, fill=fill)
                    if stroke:
                        draw.line(pts + [pts[0]], fill=stroke, width=sw)
            elif t == "path":
                d = a.get("d", "")
                toks = re.findall(r"[MLml]|-?\d*\.?\d+", d)
                cur = None
                pts = []
                i = 0
                cmd = None
                while i < len(toks):
                    tok = toks[i]
                    if tok in "MLml":
                        cmd = tok
                        i += 1
                        continue
                    if i + 1 >= len(toks):
                        break
                    x, y = float(toks[i]), float(toks[i + 1])
                    i += 2
                    if cmd == "M":
                        if len(pts) >= 2 and stroke:
                            draw.line(pts, fill=stroke, width=sw)
                        pts = [((x + ox) * scale, (y + oy) * scale)]
                    elif cmd in ("L",):
                        pts.append(((x + ox) * scale, (y + oy) * scale))
                    else:
                        pts.append(((x + ox) * scale, (y + oy) * scale))
                if len(pts) >= 2 and stroke:
                    draw.line(pts, fill=stroke, width=sw)
            elif t == "text":
                text = "".join(el.itertext())
                if not text.strip():
                    continue
                x, y = (_num(a.get("x")) + ox) * scale, (_num(a.get("y")) + oy) * scale
                size = _num(a.get("font-size"), 14) * scale
                bold = a.get("font-weight") == "bold"
                font = _font(size, bold)
                anchor = a.get("text-anchor", "start")
                try:
                    bbox = draw.textbbox((0, 0), text, font=font)
                    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
                except Exception:
                    tw, th = len(text) * size * 0.55, size
                if rot is not None and abs(rot[0] + 90) < 1:
                    # 竖排（-90°）：先画在临时图再旋转
                    pad = 4
                    tmp = Image.new("RGBA", (max(1, int(tw + 2 * pad)), max(1, int(th + 2 * pad))), (255, 255, 255, 0))
                    td = ImageDraw.Draw(tmp)
                    td.text((pad, pad), text, font=font, fill=fill or (0, 0, 0))
                    rotated = tmp.rotate(90, expand=True)
                    rx = int(x - rotated.width / 2)
                    ry = int(y - rotated.height / 2)
                    img.paste(rotated, (rx, ry), rotated)
                else:
                    if anchor == "middle":
                        x -= tw / 2
                    elif anchor == "end":
                        x -= tw
                    # SVG y 是基线；Pillow 的 y 是顶部，近似减 ascender
                    draw.text((x, y - size * 0.95), text, font=font, fill=fill or (0, 0, 0))
            elif t == "g":
                walk(el, ox, oy)
                continue
            if list(el):
                walk(el, ox, oy)

    walk(root)
    img.save(png_path, "PNG")
    return png_path


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("svg")
    ap.add_argument("png")
    ap.add_argument("--scale", type=float, default=1.0)
    a = ap.parse_args(argv)
    out = render_svg_to_png(a.svg, a.png, a.scale)
    print(out or "Pillow unavailable or SVG parse failed")
    return 0 if out else 1


if __name__ == "__main__":
    sys.exit(main())
