#!/usr/bin/env python3
"""纯标准库的 PNG 解码 + TIFF 写入/读取（Pillow 不可用时的降级通道）。

支持：PNG 8-bit 灰度/RGB/RGBA（非隔行），TIFF 未压缩 / Deflate(Adobe) 写出，
以及读取 TIFF 头部关键标签（尺寸/压缩/分辨率/位深/通道数）。
LZW/PackBits/JPEG 压缩的写出仍需 Pillow；缺失时本模块会如实返回未支持。
"""
from __future__ import annotations

import struct
import zlib


# --------------------------------------------------------------------------
# PNG 解码（8-bit，非隔行）
# --------------------------------------------------------------------------
def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def decode_png(data: bytes):
    """返回 (width, height, channels, bytes)。channels: 1/3/4。"""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos = 8
    width = height = bitdepth = colortype = interlace = None
    idat = []
    while pos + 8 <= len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        ctype = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            width, height, bitdepth, colortype, _comp, _filt, interlace = struct.unpack(">IIBBBBB", chunk)
        elif ctype == b"IDAT":
            idat.append(chunk)
        elif ctype == b"IEND":
            break
    if bitdepth != 8:
        raise ValueError(f"only 8-bit PNG supported (got {bitdepth})")
    if interlace:
        raise ValueError("interlaced PNG not supported")
    channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(colortype)
    if channels is None:
        raise ValueError(f"unsupported PNG color type {colortype}")
    raw = zlib.decompress(b"".join(idat))
    stride = width * channels
    out = bytearray(height * stride)
    prev = bytearray(stride)
    p = 0
    for y in range(height):
        ftype = raw[p]
        p += 1
        line = bytearray(raw[p:p + stride])
        p += stride
        if ftype == 0:
            pass
        elif ftype == 1:
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                up_left = prev[i - channels] if i >= channels else 0
                line[i] = (line[i] + _paeth(left, prev[i], up_left)) & 0xFF
        else:
            raise ValueError(f"bad PNG filter {ftype}")
        out[y * stride:(y + 1) * stride] = line
        prev = line
    return width, height, channels, bytes(out)


# --------------------------------------------------------------------------
# 像素格式转换
# --------------------------------------------------------------------------
def to_gray8(px: bytes, channels: int) -> bytes:
    if channels == 1:
        return px
    step = channels
    out = bytearray(len(px) // step)
    for i in range(len(out)):
        o = i * step
        if step >= 3:
            r, g, b = px[o], px[o + 1], px[o + 2]
            out[i] = (299 * r + 587 * g + 114 * b + 500) // 1000
        else:
            out[i] = px[o]
    return bytes(out)


def to_cmyk8(px: bytes, channels: int) -> bytes:
    if channels < 3:
        g = to_gray8(px, channels)
        out = bytearray(len(g) * 4)
        for i, v in enumerate(g):
            out[i * 4 + 3] = 255 - v
        return bytes(out)
    out = bytearray((len(px) // channels) * 4)
    for i in range(len(out) // 4):
        o = i * channels
        r, g, b = px[o], px[o + 1], px[o + 2]
        out[i * 4] = 255 - r
        out[i * 4 + 1] = 255 - g
        out[i * 4 + 2] = 255 - b
        out[i * 4 + 3] = 0
    return bytes(out)


def to_rgb8(px: bytes, channels: int) -> bytes:
    if channels == 3:
        return px
    n = len(px) // channels
    out = bytearray(n * 3)
    for i in range(n):
        o = i * channels
        if channels >= 3:
            out[i * 3:i * 3 + 3] = px[o:o + 3]
        else:
            v = px[o]
            out[i * 3] = out[i * 3 + 1] = out[i * 3 + 2] = v
    return bytes(out)


def alpha_plane(px: bytes, channels: int) -> bytes:
    if channels in (2, 4):
        return bytes(px[i * channels + channels - 1] for i in range(len(px) // channels))
    return b"\xff" * (len(px) // channels)


def to_rgba8(px: bytes, channels: int) -> bytes:
    rgb = to_rgb8(px, channels)
    if channels in (2, 4):
        a = alpha_plane(px, channels)
        out = bytearray(len(rgb) // 3 * 4)
        out[0::4] = rgb[0::3]
        out[1::4] = rgb[1::3]
        out[2::4] = rgb[2::3]
        out[3::4] = a
        return bytes(out)
    out = bytearray(len(rgb) // 3 * 4)
    out[0::4] = rgb[0::3]
    out[1::4] = rgb[1::3]
    out[2::4] = rgb[2::3]
    out[3::4] = b"\xff" * (len(rgb) // 3)
    return bytes(out)


def to_la8(px: bytes, channels: int) -> bytes:
    g = to_gray8(px, channels)
    a = alpha_plane(px, channels)
    out = bytearray(len(g) * 2)
    out[0::2] = g
    out[1::2] = a
    return bytes(out)


# --------------------------------------------------------------------------
# TIFF 写出
# --------------------------------------------------------------------------
def write_tiff(path: str, width: int, height: int, samples: int, pixels: bytes,
               compression: str = "none", dpi: float = 300.0, photometric: int | None = None,
               extra_alpha: bool = False):
    """写 8-bit TIFF。compression: none | deflate。samples: 1/3/4/5。"""
    if len(pixels) != width * height * samples:
        raise ValueError("pixel buffer size mismatch")
    comp = 1
    if compression in ("deflate", "adobe_deflate", "tiff_adobe_deflate", "zip", "zlib"):
        payload = zlib.compress(pixels, 6)
        comp = 8
    elif compression in ("none", "raw", "uncompressed", ""):
        payload = pixels
    else:
        raise ValueError(f"compression {compression!r} needs Pillow")
    if photometric is None:
        photometric = {1: 1, 3: 2, 4: 2, 5: 5}[samples]
    resolutions = [(int(round(dpi * 10000)), 10000)] * 2

    entries = []  # (tag, type, count, value_bytes_or_int)

    def add_short(tag, values):
        vals = values if isinstance(values, (list, tuple)) else [values]
        data = b"".join(struct.pack("<H", int(v)) for v in vals)
        entries.append((tag, 3, len(vals), data))

    def add_long(tag, values):
        vals = values if isinstance(values, (list, tuple)) else [values]
        data = b"".join(struct.pack("<I", int(v)) for v in vals)
        entries.append((tag, 4, len(vals), data))

    def add_rational(tag, pairs):
        data = b"".join(struct.pack("<II", int(n), int(d)) for n, d in pairs)
        entries.append((tag, 5, len(pairs), data))

    add_long(256, width)
    add_long(257, height)
    add_short(258, [8] * samples)
    add_short(259, comp)
    add_short(262, photometric)
    add_long(273, 0)  # StripOffsets placeholder
    add_short(277, samples)
    add_long(278, height)
    add_long(279, len(payload))
    add_rational(282, [resolutions[0]])
    add_rational(283, [resolutions[1]])
    add_short(284, 1)
    add_short(296, 2)  # inch
    add_short(305, 0)  # placeholder ASCII
    if extra_alpha and samples in (2, 4):
        add_short(338, 2)  # unassociated alpha

    # 处理 ASCII Software：手工替换占位条目
    entries = [e for e in entries if e[0] != 305]
    sw = b"weekly-skill-export\x00"
    entries.append((305, 2, len(sw), sw))
    entries.sort(key=lambda e: e[0])

    n = len(entries)
    header = struct.pack("<2sHI", b"II", 42, 8)
    ifd_size = 2 + n * 12 + 4
    data_offset = 8 + ifd_size
    # 先计算额外数据布局
    extra_blobs = []
    for tag, typ, count, data in entries:
        unit = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8}[typ] * count
        if unit <= 4:
            extra_blobs.append(None)
        else:
            extra_blobs.append(data_offset)
            data_offset += len(data)
            if data_offset % 2:
                data_offset += 1
    strip_offset = data_offset
    # 回填 StripOffsets（index 一定存在且是 LONG，值可内联）
    final_entries = []
    for i, (tag, typ, count, data) in enumerate(entries):
        if tag == 273:
            data = struct.pack("<I", strip_offset)
        final_entries.append((tag, typ, count, data, extra_blobs[i], entries[i][0] == 305 and False))

    out = bytearray(header)
    out += struct.pack("<H", n)
    extra_data = bytearray()
    for i, (tag, typ, count, data, blob_off, _) in enumerate(final_entries):
        unit = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8}[typ] * count
        out += struct.pack("<HHI", tag, typ, count)
        if unit <= 4:
            out += data.ljust(4, b"\x00")
        else:
            out += struct.pack("<I", blob_off)
            extra_data += data
            if len(data) % 2:
                extra_data += b"\x00"
    out += struct.pack("<I", 0)  # next IFD
    out += extra_data
    out += payload
    with open(path, "wb") as fh:
        fh.write(out)


# --------------------------------------------------------------------------
# TIFF 读取（头部关键标签）
# --------------------------------------------------------------------------
_TIFF_TYPES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8}
_COMPRESSION = {1: "none", 5: "lzw", 8: "deflate", 32946: "deflate", 32773: "packbits", 7: "jpeg", 50000: "zstd", 50001: "webp"}
_PHOTOMETRIC = {0: "L", 1: "L", 2: "RGB", 3: "P"}


def read_tiff_header(path: str):
    with open(path, "rb") as fh:
        data = fh.read()
    if data[:2] == b"II":
        endian = "<"
        (magic,) = struct.unpack("<H", data[2:4])
        if magic != 42:
            raise ValueError("not a classic TIFF")
    elif data[:2] == b"MM":
        endian = ">"
        (magic,) = struct.unpack(">H", data[2:4])
        if magic != 42:
            raise ValueError("not a classic TIFF")
    else:
        raise ValueError("not a TIFF")
    (ifd_off,) = struct.unpack(endian + "I", data[4:8])
    (n,) = struct.unpack(endian + "H", data[ifd_off:ifd_off + 2])
    tags = {}
    pos = ifd_off + 2
    for _ in range(n):
        tag, typ, count = struct.unpack(endian + "HHI", data[pos:pos + 8])
        pos += 8
        unit = _TIFF_TYPES.get(typ, 1)
        total = unit * count
        raw = data[pos:pos + 4]
        pos += 4
        if total <= 4:
            chunk = raw[:total]
        else:
            (off,) = struct.unpack(endian + "I", raw)
            chunk = data[off:off + total]
        vals = []
        if typ == 3:
            vals = list(struct.unpack(endian + "H" * count, chunk))
        elif typ == 4:
            vals = list(struct.unpack(endian + "I" * count, chunk))
        elif typ == 5:
            for i in range(count):
                num, den = struct.unpack(endian + "II", chunk[i * 8:(i + 1) * 8])
                vals.append(num / den if den else 0.0)
        elif typ == 2:
            vals = [chunk.rstrip(b"\x00").decode("latin-1", "replace")]
        tags[tag] = vals
    width = tags.get(256, [None])[0]
    height = tags.get(257, [None])[0]
    samples = tags.get(277, [1])[0]
    comp = _COMPRESSION.get(tags.get(259, [1])[0], str(tags.get(259, [1])[0]))
    photo = tags.get(262, [None])[0]
    xres = tags.get(282, [None])[0]
    yres = tags.get(283, [None])[0]
    unit = tags.get(296, [2])[0]
    bits = tags.get(258, [8])
    if unit == 3:  # cm
        xres = xres / 2.54 if xres else xres
        yres = yres / 2.54 if yres else yres
    mode = _PHOTOMETRIC.get(photo, "?")
    if samples == 4:
        mode = "RGBA"
    elif samples == 2:
        mode = "LA"
    elif samples == 5:
        mode = "CMYK"
    elif mode == "RGB":
        mode = "RGB"
    return {
        "format": "tiff", "width_px": width, "height_px": height, "frames": 1,
        "mode": mode, "samples": samples, "bits": bits[0] if bits else 8,
        "compression": comp, "dpi_x": xres, "dpi_y": yres,
    }
