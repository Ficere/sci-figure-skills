#!/usr/bin/env python3
"""Minimal image IO for figure inspection (stdlib preferred; PIL optional).

- read_image(path) -> (width, height, rows, info); rows are lists of (r,g,b) tuples.
  Uses Pillow when available (any format), otherwise a stdlib PNG decoder
  (8-bit gray/RGB/RGBA, non-interlaced, all 5 filters).
- write_png(path, width, height, rows)  -> stdlib zlib PNG writer.
- image_info(path) -> width/height/format without decoding when possible.
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

try:  # optional fast path; never required for the self-check
    from PIL import Image  # type: ignore
except Exception:  # noqa: BLE001
    Image = None


def png_size(raw: bytes):
    if len(raw) >= 24 and raw[:8] == b"\x89PNG\r\n\x1a\n" and raw[12:16] == b"IHDR":
        w, h = struct.unpack(">II", raw[16:24])
        bit_depth, color_type = raw[24], raw[25]
        return w, h, bit_depth, color_type
    return None


def jpeg_size(raw: bytes):
    if not raw.startswith(b"\xff\xd8"):
        return None
    i = 2
    while i + 9 < len(raw):
        if raw[i] != 0xFF:
            i += 1
            continue
        marker = raw[i + 1]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            h, w = struct.unpack(">HH", raw[i + 5:i + 9])
            return w, h
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        seglen = struct.unpack(">H", raw[i + 2:i + 4])[0]
        i += 2 + seglen
    return None


def image_info(path: Path):
    raw = Path(path).read_bytes()
    info = {"path": str(path), "bytes": len(raw), "format": "unknown", "width": None, "height": None}
    p = png_size(raw)
    if p:
        info.update(format="png", width=p[0], height=p[1], bit_depth=p[2], color_type=p[3])
        return info
    j = jpeg_size(raw)
    if j:
        info.update(format="jpeg", width=j[0], height=j[1])
        return info
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        info.update(format="gif", width=struct.unpack("<H", raw[6:8])[0],
                    height=struct.unpack("<H", raw[8:10])[0])
        return info
    if raw[:2] == b"BM":
        info.update(format="bmp", width=struct.unpack("<i", raw[18:22])[0],
                    height=abs(struct.unpack("<i", raw[22:26])[0]))
        return info
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        info["format"] = "webp"
    if Image is not None:
        try:
            with Image.open(path) as im:
                info.update(format=im.format, width=im.width, height=im.height)
        except Exception:
            pass
    return info


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def read_png_stdlib(path: Path):
    raw = Path(path).read_bytes()
    sig = png_size(raw)
    if not sig or raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    w, h, bit_depth, color_type = sig
    if bit_depth != 8 or color_type not in (0, 2, 4, 6):
        raise ValueError(f"unsupported PNG (bit_depth={bit_depth}, color_type={color_type}); use Pillow")
    ch = {0: 1, 2: 3, 4: 2, 6: 4}[color_type]
    pos = 8
    idat = []
    while pos + 8 <= len(raw):
        length, ctype = struct.unpack(">I4s", raw[pos:pos + 8])
        data = raw[pos + 8:pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            interlace = data[12] if len(data) > 12 else 0
            if interlace:
                raise ValueError("interlaced PNG unsupported without Pillow")
        elif ctype == b"IDAT":
            idat.append(data)
        elif ctype == b"IEND":
            break
    if not idat:
        raise ValueError("PNG has no IDAT")
    data = zlib.decompress(b"".join(idat))
    stride = w * ch
    rows = []
    prev = bytearray(stride)
    p = 0
    for _ in range(h):
        ftype = data[p]
        p += 1
        line = bytearray(data[p:p + stride])
        p += stride
        if ftype == 1:
            for i in range(ch, stride):
                line[i] = (line[i] + line[i - ch]) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                left = line[i - ch] if i >= ch else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                left = line[i - ch] if i >= ch else 0
                up = prev[i]
                ul = prev[i - ch] if i >= ch else 0
                line[i] = (line[i] + _paeth(left, up, ul)) & 0xFF
        elif ftype != 0:
            raise ValueError(f"bad PNG filter {ftype}")
        rgb = []
        for x in range(w):
            base = x * ch
            if ch == 1:
                g = line[base]
                rgb.append((g, g, g))
            elif ch == 2:
                g = line[base]
                rgb.append((g, g, g))
            elif ch == 3:
                rgb.append((line[base], line[base + 1], line[base + 2]))
            else:
                rgb.append((line[base], line[base + 1], line[base + 2]))
        rows.append(rgb)
        prev = line
    return w, h, rows


def read_image(path: Path):
    """Return (width, height, rows[(r,g,b)], info)."""
    path = Path(path)
    info = image_info(path)
    if Image is not None:
        try:
            with Image.open(path) as im:
                im = im.convert("RGB")
                w, h = im.size
                px = list(im.getdata())
                rows = [px[y * w:(y + 1) * w] for y in range(h)]
                return w, h, rows, info
        except Exception:
            pass
    if info.get("format") == "png":
        w, h, rows = read_png_stdlib(path)
        return w, h, rows, info
    raise RuntimeError(f"cannot decode {path.name} (format={info.get('format')}); "
                       "install Pillow or convert the image to PNG")


def _chunk(ctype: bytes, data: bytes):
    return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)


def write_png(path: Path, width: int, height: int, rows):
    """rows: list[height] of list[width] of (r,g,b) ints."""
    raw = bytearray()
    for row in rows:
        raw.append(0)
        for px in row:
            raw.extend((int(px[0]) & 0xFF, int(px[1]) & 0xFF, int(px[2]) & 0xFF))
    data = b"\x89PNG\r\n\x1a\n"
    data += _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    data += _chunk(b"IDAT", zlib.compress(bytes(raw), 6))
    data += _chunk(b"IEND", b"")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(data)


def clip_rows(rows, box, scale=1):
    """Crop to box (x0,y0,x1,y1) and optionally nearest-neighbor upscale."""
    x0, y0, x1, y1 = box
    out = []
    for y in range(y0, y1):
        src = rows[y] if 0 <= y < len(rows) else [(255, 255, 255)] * max(0, x1 - x0)
        row = [src[x] if 0 <= x < len(src) else (255, 255, 255) for x in range(x0, x1)]
        if scale > 1:
            row = [px for px in row for _ in range(scale)]
        for _ in range(scale):
            out.append(list(row))
    return out
