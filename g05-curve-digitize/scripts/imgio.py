#!/usr/bin/env python3
"""imgio.py - dependency-free raster IO and colour helpers for digitize.py.

Decoder chain for PNG : pure-stdlib PNG decoder (8/16-bit, gray/RGB/palette/
                        gray+alpha/RGBA, non-interlaced) -> Pillow if installed.
Decoder chain for JPEG: Pillow if installed -> pure-python baseline JPEG
                        decoder (jpeg_lite) -> external converters
                        (sips / magick / convert / ffmpeg / djpeg / gm).
PNG writer            : pure stdlib (used for diagnostics and self-check
                        fixtures); the submitted Skill package only ships text.

No third-party module is required.  Everything degrades with an honest
RasterError so that digitize.py can still emit result.json.
"""
from __future__ import annotations

import os
import shutil
import struct
import subprocess
import tempfile
import zlib

PNG_SIG = b"\x89PNG\r\n\x1a\n"


class RasterError(Exception):
    """Raised when an image cannot be decoded by the available routes."""


class Raster:
    """8-bit RGB image: ``rgb`` is a flat bytearray of width*height*3 bytes."""

    __slots__ = ("width", "height", "rgb", "source", "format", "decoder")

    def __init__(self, width, height, rgb, source="", format="", decoder=""):
        self.width = int(width)
        self.height = int(height)
        self.rgb = rgb
        self.source = source
        self.format = format
        self.decoder = decoder

    def to_bytes(self):
        return bytes(self.rgb)

    def copy(self):
        return Raster(self.width, self.height, bytearray(self.rgb),
                      self.source, self.format, self.decoder)

    def pixel(self, x, y):
        i = (y * self.width + x) * 3
        return self.rgb[i], self.rgb[i + 1], self.rgb[i + 2]

    def set_pixel(self, x, y, r, g, b):
        if 0 <= x < self.width and 0 <= y < self.height:
            i = (y * self.width + x) * 3
            self.rgb[i] = r
            self.rgb[i + 1] = g
            self.rgb[i + 2] = b

    def set_rgb(self, x, y, rgb):
        self.set_pixel(x, y, rgb[0], rgb[1], rgb[2])

    def get_rgb(self, x, y):
        i = (y * self.width + x) * 3
        return self.rgb[i], self.rgb[i + 1], self.rgb[i + 2]


# --------------------------------------------------------------------------
# PNG decoding (pure stdlib)
# --------------------------------------------------------------------------

def _paeth(a, b, c):
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _unfilter(raw, width, height, bpp, stride):
    """Undo PNG scanline filters.  ``raw`` excludes the 1-byte filter type."""
    out = bytearray(height * stride)
    prev = bytearray(stride)
    pos = 0
    for y in range(height):
        f = raw[pos]
        pos += 1
        line = bytearray(raw[pos:pos + stride])
        pos += stride
        if f == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif f == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif f == 3:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 255
        elif f == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + _paeth(a, b, c)) & 255
        elif f != 0:
            raise RasterError("unsupported PNG filter type %d" % f)
        out[y * stride:(y + 1) * stride] = line
        prev = line
    return out


def _png_palette(plte):
    pal = []
    for i in range(0, len(plte) - 2, 3):
        pal.append((plte[i], plte[i + 1], plte[i + 2]))
    return pal


def decode_png(data):
    """Decode an 8/16-bit non-interlaced PNG from bytes into a Raster."""
    if data[:8] != PNG_SIG:
        raise RasterError("not a PNG")
    pos = 8
    ihdr = None
    idat = []
    plte = None
    n = len(data)
    while pos + 8 <= n:
        ln, typ = struct.unpack(">I4s", data[pos:pos + 8])
        pos += 8
        chunk = data[pos:pos + ln]
        pos += ln + 4
        if typ == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", chunk[:13])
        elif typ == b"IDAT":
            idat.append(chunk)
        elif typ == b"PLTE":
            plte = chunk
        elif typ == b"IEND":
            break
    if not ihdr:
        raise RasterError("PNG has no IHDR")
    w, h, bd, ct, _comp, _filt, inter = ihdr
    if inter != 0:
        raise RasterError("interlaced (Adam7) PNG is not supported by the stdlib decoder")
    if ct not in (0, 2, 3, 4, 6):
        raise RasterError("PNG colour type %d is not supported" % ct)
    if bd not in (1, 2, 4, 8, 16):
        raise RasterError("PNG bit depth %d is not supported" % bd)
    if not idat:
        raise RasterError("PNG has no IDAT")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ct]
    try:
        raw = zlib.decompress(b"".join(idat))
    except zlib.error as exc:
        raise RasterError("PNG zlib error: %s" % exc)

    out = bytearray(w * h * 3)

    if bd >= 8:
        bpp = channels * (bd // 8)
        stride = w * bpp
        if len(raw) < h * (stride + 1):
            raise RasterError("PNG data truncated")
        lines = _unfilter(raw, w, h, bpp, stride)
        if bd == 8:
            if ct == 2:
                out[:] = lines
            elif ct == 6:
                full = b"\xff" * w
                for y in range(h):
                    line = lines[y * stride:(y + 1) * stride]
                    base = y * w * 3
                    if line[3::4] == full:
                        out[base:base + w * 3:3] = line[0::4]
                        out[base + 1:base + w * 3:3] = line[1::4]
                        out[base + 2:base + w * 3:3] = line[2::4]
                    else:
                        # composite transparent pixels over white
                        for x in range(w):
                            a = line[4 * x + 3]
                            i = base + 3 * x
                            if a == 255:
                                out[i] = line[4 * x]
                                out[i + 1] = line[4 * x + 1]
                                out[i + 2] = line[4 * x + 2]
                            else:
                                ia = 255 - a
                                out[i] = (line[4 * x] * a + 255 * ia + 127) // 255
                                out[i + 1] = (line[4 * x + 1] * a + 255 * ia + 127) // 255
                                out[i + 2] = (line[4 * x + 2] * a + 255 * ia + 127) // 255
            elif ct == 0:
                for y in range(h):
                    line = lines[y * stride:(y + 1) * stride]
                    base = y * w * 3
                    out[base:base + w * 3:3] = line
                    out[base + 1:base + w * 3:3] = line
                    out[base + 2:base + w * 3:3] = line
            elif ct == 4:
                full = b"\xff" * w
                for y in range(h):
                    line = lines[y * stride:(y + 1) * stride]
                    base = y * w * 3
                    if line[1::2] == full:
                        out[base:base + w * 3:3] = line[0::2]
                        out[base + 1:base + w * 3:3] = line[0::2]
                        out[base + 2:base + w * 3:3] = line[0::2]
                    else:
                        for x in range(w):
                            g = line[2 * x]
                            a = line[2 * x + 1]
                            v = (g * a + 255 * (255 - a) + 127) // 255
                            i = base + 3 * x
                            out[i] = v
                            out[i + 1] = v
                            out[i + 2] = v
            else:  # palette
                if plte is None:
                    raise RasterError("palette PNG has no PLTE")
                pal = _png_palette(plte)
                lut = bytearray(256 * 3)
                for idx in range(min(256, len(pal))):
                    lut[idx * 3] = pal[idx][0]
                    lut[idx * 3 + 1] = pal[idx][1]
                    lut[idx * 3 + 2] = pal[idx][2]
                for y in range(h):
                    line = lines[y * stride:(y + 1) * stride]
                    base = y * w * 3
                    row = bytearray(w * 3)
                    for x, idx in enumerate(line):
                        row[x * 3] = lut[idx * 3]
                        row[x * 3 + 1] = lut[idx * 3 + 1]
                        row[x * 3 + 2] = lut[idx * 3 + 2]
                    out[base:base + w * 3] = row
        else:  # 16-bit: keep the high byte of each channel
            if ct == 2:
                for y in range(h):
                    line = lines[y * stride:(y + 1) * stride]
                    base = y * w * 3
                    out[base:base + w * 3:3] = line[0::6]
                    out[base + 1:base + w * 3:3] = line[2::6]
                    out[base + 2:base + w * 3:3] = line[4::6]
            elif ct == 6:
                for y in range(h):
                    line = lines[y * stride:(y + 1) * stride]
                    base = y * w * 3
                    out[base:base + w * 3:3] = line[0::8]
                    out[base + 1:base + w * 3:3] = line[2::8]
                    out[base + 2:base + w * 3:3] = line[4::8]
            elif ct == 0:
                for y in range(h):
                    line = lines[y * stride:(y + 1) * stride]
                    base = y * w * 3
                    out[base:base + w * 3:3] = line[0::2]
                    out[base + 1:base + w * 3:3] = line[0::2]
                    out[base + 2:base + w * 3:3] = line[0::2]
            elif ct == 4:
                for y in range(h):
                    line = lines[y * stride:(y + 1) * stride]
                    base = y * w * 3
                    out[base:base + w * 3:3] = line[0::4]
                    out[base + 1:base + w * 3:3] = line[0::4]
                    out[base + 2:base + w * 3:3] = line[0::4]
            else:
                raise RasterError("16-bit palette PNG is not supported")
    else:  # 1/2/4-bit samples
        bits = channels * bd
        stride = (w * bits + 7) // 8
        if len(raw) < h * (stride + 1):
            raise RasterError("PNG data truncated")
        lines = _unfilter(raw, w, h, 1, stride)
        maxv = (1 << bd) - 1
        if ct == 3 and plte is None:
            raise RasterError("palette PNG has no PLTE")
        pal = _png_palette(plte) if plte is not None else []
        for y in range(h):
            line = lines[y * stride:(y + 1) * stride]
            for x in range(w):
                bitpos = x * bd
                byte = line[bitpos >> 3]
                shift = 8 - bd - (bitpos & 7)
                v = (byte >> shift) & maxv
                if ct == 3:
                    c = pal[v] if v < len(pal) else (0, 0, 0)
                else:
                    g = (v * 255 + maxv // 2) // maxv
                    c = (g, g, g)
                i = (y * w + x) * 3
                out[i] = c[0]
                out[i + 1] = c[1]
                out[i + 2] = c[2]
    return Raster(w, h, out, format="PNG", decoder="stdlib-png")


def encode_png(raster, level=6):
    """Encode a Raster (RGB) as PNG using only the standard library."""
    w, h = raster.width, raster.height

    def chunk(tag, payload):
        c = struct.pack(">I", len(payload)) + tag + payload
        return c + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    raw = bytearray()
    stride = w * 3
    rgb = raster.rgb
    for y in range(h):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    return (PNG_SIG
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), level))
            + chunk(b"IEND", b""))


def save_png(path, raster, level=6):
    with open(path, "wb") as fh:
        fh.write(encode_png(raster, level))


# --------------------------------------------------------------------------
# JPEG / generic loading
# --------------------------------------------------------------------------

def _load_with_pil(path):
    try:
        from PIL import Image  # type: ignore
    except Exception:
        return None
    try:
        im = Image.open(path)
        im = im.convert("RGB")
        w, h = im.size
        data = im.tobytes()
        if len(data) != w * h * 3:
            return None
        return Raster(w, h, bytearray(data), source=str(path), format="PIL",
                      decoder="pillow")
    except Exception:
        return None


def _load_with_jpeg_lite(path):
    with open(path, "rb") as fh:
        data = fh.read()
    try:
        import jpeg_lite  # type: ignore
    except Exception:
        return None
    try:
        w, h, rgb = jpeg_lite.decode_jpeg(data)
        return Raster(w, h, rgb, source=str(path), format="JPEG",
                      decoder="stdlib-jpeg")
    except Exception:
        return None


def _load_with_external(path):
    exe = None
    cmd = None
    if shutil.which("sips"):
        exe, cmd = "sips", "sips -s format png {src} --out {dst}"
    elif shutil.which("magick"):
        exe, cmd = "magick", "magick {src} {dst}"
    elif shutil.which("convert"):
        exe, cmd = "convert", "convert {src} {dst}"
    elif shutil.which("ffmpeg"):
        exe, cmd = "ffmpeg", "ffmpeg -y -loglevel error -i {src} {dst}"
    elif shutil.which("djpeg"):
        exe, cmd = "djpeg", "djpeg -pnm {src} > {dst}.pnm"
    elif shutil.which("gm"):
        exe, cmd = "gm", "gm convert {src} {dst}"
    if not exe:
        return None
    tmpdir = tempfile.mkdtemp(prefix="digitize_ext_")
    dst = os.path.join(tmpdir, "converted.png")
    try:
        full = cmd.format(src=shlex_quote(path), dst=shlex_quote(dst))
        subprocess.run(full, shell=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=120, check=False)
        if not os.path.exists(dst) or os.path.getsize(dst) == 0:
            return None
        with open(dst, "rb") as fh:
            r = decode_png(fh.read())
        r.source = str(path)
        r.decoder = "external:" + exe
        return r
    except Exception:
        return None
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def shlex_quote(s):
    return "'" + str(s).replace("'", "'\\''") + "'"


def sniff_format(data):
    if data[:8] == PNG_SIG:
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:2] == b"BM":
        return "bmp"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    return "unknown"


def load_image(path):
    """Load PNG/JPEG (also BMP/GIF/WebP/TIFF when Pillow or a converter exists).

    Returns a Raster or raises RasterError(attempted routes).
    """
    if not os.path.exists(path):
        raise RasterError("image file not found: %s" % path)
    with open(path, "rb") as fh:
        head = fh.read(16)
    fmt = sniff_format(head)
    tried = []
    errors = []
    if fmt == "png":
        try:
            with open(path, "rb") as fh:
                r = decode_png(fh.read())
            r.source = str(path)
            return r
        except RasterError as exc:
            tried.append("stdlib-png")
            errors.append(str(exc))
    for name, fn in (("pillow", _load_with_pil),
                     ("stdlib-jpeg", _load_with_jpeg_lite),
                     ("external-converter", _load_with_external)):
        if fmt == "png" and name in ("stdlib-jpeg", "external-converter"):
            # PNG still benefits from pillow (interlaced / exotic) and converters
            pass
        r = fn(path)
        tried.append(name)
        if r is not None:
            r.source = str(path)
            return r
        errors.append("%s: unavailable or failed" % name)
    raise RasterError("could not decode %s (%s); tried: %s" % (
        path, fmt, ", ".join(tried)))


# --------------------------------------------------------------------------
# Colour helpers
# --------------------------------------------------------------------------

# matplotlib tab10 + common CSS colours
COLOR_NAMES = {
    "black": (0, 0, 0), "k": (0, 0, 0), "white": (255, 255, 255),
    "red": (255, 0, 0), "r": (255, 0, 0), "green": (0, 128, 0),
    "g": (0, 128, 0), "blue": (0, 0, 255), "b": (0, 0, 255),
    "cyan": (0, 255, 255), "c": (0, 255, 255), "magenta": (255, 0, 255),
    "m": (255, 0, 255), "yellow": (255, 255, 0), "y": (255, 255, 0),
    "orange": (255, 165, 0), "purple": (128, 0, 128),
    "gray": (128, 128, 128), "grey": (128, 128, 128),
    "silver": (192, 192, 192), "maroon": (128, 0, 0),
    "olive": (128, 128, 0), "navy": (0, 0, 128), "teal": (0, 128, 128),
    "lime": (0, 255, 0), "aqua": (0, 255, 255), "fuchsia": (255, 0, 255),
    "brown": (165, 42, 42), "pink": (255, 192, 203),
    "darkblue": (0, 0, 139), "darkgreen": (0, 100, 0), "darkred": (139, 0, 0),
    "steelblue": (70, 130, 180), "crimson": (220, 20, 60),
    "forestgreen": (34, 139, 34), "royalblue": (65, 105, 225),
    "darkorange": (255, 140, 0), "indigo": (75, 0, 130),
    "gold": (255, 215, 0), "tomato": (255, 99, 71),
    "tab:blue": (31, 119, 180), "tab:orange": (255, 127, 14),
    "tab:green": (44, 160, 44), "tab:red": (214, 39, 40),
    "tab:purple": (148, 103, 189), "tab:brown": (140, 86, 75),
    "tab:pink": (227, 119, 194), "tab:gray": (127, 127, 127),
    "tab:grey": (127, 127, 127), "tab:olive": (188, 189, 34),
    "tab:cyan": (23, 190, 207),
    "c0": (31, 119, 180), "c1": (255, 127, 14), "c2": (44, 160, 44),
    "c3": (214, 39, 40), "c4": (148, 103, 189), "c5": (140, 86, 75),
    "c6": (227, 119, 194), "c7": (127, 127, 127), "c8": (188, 189, 34),
    "c9": (23, 190, 207),
}

TAB10 = [
    (31, 119, 180), (255, 127, 14), (44, 160, 44), (214, 39, 40),
    (148, 103, 189), (140, 86, 75), (227, 119, 194), (127, 127, 127),
    (188, 189, 34), (23, 190, 207),
]


def _clamp8(v):
    v = int(round(float(v)))
    return 0 if v < 0 else (255 if v > 255 else v)


def parse_color(value):
    """Parse a colour given as hex string / rgb list / name / css string.

    Returns (r, g, b) or None.
    """
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        vals = [v for v in value if isinstance(v, (int, float))]
        if len(vals) == 3:
            # tolerate 0-1 floats
            if all(0 <= v <= 1 for v in vals) and any(isinstance(v, float) for v in vals):
                return tuple(_clamp8(v * 255) for v in vals)
            return tuple(_clamp8(v) for v in vals)
        if len(vals) == 1:
            g = _clamp8(vals[0])
            return (g, g, g)
        return None
    if isinstance(value, dict):
        for k in ("hex", "color", "colour", "rgb", "value"):
            if k in value:
                c = parse_color(value[k])
                if c:
                    return c
        if all(k in value for k in ("r", "g", "b")):
            return (_clamp8(value["r"]), _clamp8(value["g"]), _clamp8(value["b"]))
        return None
    s = str(value).strip()
    if not s:
        return None
    low = s.lower().replace(" ", "")
    if low in COLOR_NAMES:
        return COLOR_NAMES[low]
    if low.startswith("#"):
        h = low[1:]
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        if len(h) >= 6:
            try:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
            except ValueError:
                return None
    if low.startswith("0x") and len(low) >= 8:
        try:
            return (int(low[2:4], 16), int(low[4:6], 16), int(low[6:8], 16))
        except ValueError:
            return None
    if low.startswith("rgb"):
        inner = low[low.find("(") + 1:low.rfind(")")]
        parts = [p.strip() for p in inner.split(",")]
        if len(parts) >= 3:
            vals = []
            for p in parts[:3]:
                if p.endswith("%"):
                    vals.append(float(p[:-1]) * 2.55)
                else:
                    vals.append(float(p))
            return tuple(_clamp8(v) for v in vals)
    # bare 6-digit hex without '#'
    if len(low) == 6 and all(ch in "0123456789abcdef" for ch in low):
        try:
            return (int(low[0:2], 16), int(low[2:4], 16), int(low[4:6], 16))
        except ValueError:
            return None
    return None


def rgb_to_hex(rgb):
    return "#%02x%02x%02x" % (int(rgb[0]), int(rgb[1]), int(rgb[2]))


def luminance(rgb):
    return (299 * rgb[0] + 587 * rgb[1] + 114 * rgb[2]) // 1000


def chroma(rgb):
    return max(rgb) - min(rgb)


def is_dark(rgb, lum_max=95, chroma_max=60):
    return luminance(rgb) < lum_max and chroma(rgb) < chroma_max


def color_distance(a, b):
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5


if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]:
        r = load_image(p)
        print(p, r.width, r.height, r.decoder)
