#!/usr/bin/env python3
"""jpeg_lite.py - minimal pure-Python baseline JPEG decoder (stdlib only).

Supports sequential DCT JPEGs: SOF0 / SOF1, 8-bit precision, 1 or 3
components, 4:4:4 / 4:2:2 / 4:2:0 (and other integer sampling factors),
restart markers and restart intervals.  Progressive (SOF2), lossless,
arithmetic coded and 12-bit JPEGs raise ValueError so the caller can fall
back to Pillow or an external converter.

API: ``decode_jpeg(data) -> (width, height, bytearray_rgb)``
"""
from __future__ import annotations

import math

ZIGZAG = [
    0, 1, 8, 16, 9, 2, 3, 10,
    17, 24, 32, 25, 18, 11, 4, 5,
    12, 19, 26, 33, 40, 48, 41, 34,
    27, 20, 13, 6, 7, 14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36,
    29, 22, 15, 23, 30, 37, 44, 51,
    58, 59, 52, 45, 38, 31, 39, 46,
    53, 60, 61, 54, 47, 55, 62, 63,
]

# cosine basis: COS[u][x] = 0.5 * C(u) * cos((2x+1) u pi / 16)
COS = [[0.0] * 8 for _ in range(8)]
for _u in range(8):
    _c = 1.0 / math.sqrt(2.0) if _u == 0 else 1.0
    for _x in range(8):
        COS[_u][_x] = 0.5 * _c * math.cos((2 * _x + 1) * _u * math.pi / 16.0)


class _BitReader:
    __slots__ = ("data", "pos", "bitbuf", "bitcnt")

    def __init__(self, data):
        self.data = data
        self.pos = 0
        self.bitbuf = 0
        self.bitcnt = 0

    def seek(self, pos):
        self.pos = pos
        self.bitbuf = 0
        self.bitcnt = 0

    def _fill(self):
        if self.pos < len(self.data):
            self.bitbuf = (self.bitbuf << 8) | self.data[self.pos]
            self.pos += 1
            self.bitcnt += 8

    def bit(self):
        if self.bitcnt == 0:
            self._fill()
        if self.bitcnt == 0:
            raise ValueError("JPEG bitstream exhausted")
        self.bitcnt -= 1
        return (self.bitbuf >> self.bitcnt) & 1

    def bits(self, n):
        while self.bitcnt < n:
            self._fill()
        if self.bitcnt < n:
            raise ValueError("JPEG bitstream exhausted")
        self.bitcnt -= n
        return (self.bitbuf >> self.bitcnt) & ((1 << n) - 1)


def _build_huff(counts, values):
    code = 0
    k = 0
    mincode = [0] * 17
    maxcode = [-1] * 17
    valptr = [0] * 17
    for length in range(1, 17):
        cnt = counts[length - 1]
        if cnt:
            valptr[length] = k
            mincode[length] = code
            k += cnt
            maxcode[length] = code + cnt - 1
            code += cnt
        code <<= 1
    return (mincode, maxcode, valptr, values)


def _decode_huff(br, table):
    mincode, maxcode, valptr, values = table
    code = 0
    for length in range(1, 17):
        code = (code << 1) | br.bit()
        if code <= maxcode[length]:
            idx = valptr[length] + code - mincode[length]
            if 0 <= idx < len(values):
                return values[idx]
            raise ValueError("bad JPEG Huffman value index")
    raise ValueError("bad JPEG Huffman code")


def _receive_extend(br, size):
    if size == 0:
        return 0
    v = br.bits(size)
    if v < (1 << (size - 1)):
        v -= (1 << size) - 1
    return v


def _clean_scan(data, start):
    """Strip byte stuffing; return (bytes, restart_marker_offsets, end_pos)."""
    out = bytearray()
    rsts = []
    i = start
    n = len(data)
    while i < n:
        b = data[i]
        if b == 0xFF:
            if i + 1 >= n:
                break
            nb = data[i + 1]
            if nb == 0x00:
                out.append(0xFF)
                i += 2
                continue
            if 0xD0 <= nb <= 0xD7:
                rsts.append(len(out))
                i += 2
                continue
            if nb == 0xFF:
                i += 1
                continue
            break
        out.append(b)
        i += 1
    return bytes(out), rsts, i


def _idct_into(coef, plane, pw, bx, by):
    """Inverse DCT of a natural-order 8x8 coefficient block, +128, clamp."""
    if not any(coef[1:]):
        v = int(coef[0] / 8.0 + 128.5)
        if v < 0:
            v = 0
        elif v > 255:
            v = 255
        px = bx * 8
        py = by * 8
        for y in range(8):
            base = (py + y) * pw + px
            for x in range(8):
                plane[base + x] = v
        return
    tmp = [0.0] * 64
    for v in range(8):
        base = v * 8
        row = coef[base:base + 8]
        if not any(row):
            continue
        c0, c1, c2, c3, c4, c5, c6, c7 = row
        for x in range(8):
            tmp[base + x] = (c0 * COS[0][x] + c1 * COS[1][x] + c2 * COS[2][x]
                             + c3 * COS[3][x] + c4 * COS[4][x] + c5 * COS[5][x]
                             + c6 * COS[6][x] + c7 * COS[7][x])
    px = bx * 8
    py = by * 8
    for y in range(8):
        base = (py + y) * pw + px
        cy0 = COS[0][y]
        cy1 = COS[1][y]
        cy2 = COS[2][y]
        cy3 = COS[3][y]
        cy4 = COS[4][y]
        cy5 = COS[5][y]
        cy6 = COS[6][y]
        cy7 = COS[7][y]
        for x in range(8):
            s = (tmp[x] * cy0 + tmp[8 + x] * cy1 + tmp[16 + x] * cy2
                 + tmp[24 + x] * cy3 + tmp[32 + x] * cy4 + tmp[40 + x] * cy5
                 + tmp[48 + x] * cy6 + tmp[56 + x] * cy7)
            val = int(s + 128.5)
            plane[base + x] = 0 if val < 0 else (255 if val > 255 else val)


def _parse_dqt(seg, qt):
    pos = 0
    n = len(seg)
    while pos < n:
        pq_tq = seg[pos]
        pos += 1
        pq = pq_tq >> 4
        tq = pq_tq & 15
        if pq == 0:
            table = list(seg[pos:pos + 64])
            pos += 64
        else:
            table = []
            for k in range(64):
                table.append((seg[pos] << 8) | seg[pos + 1])
                pos += 2
        qt[tq] = table


def _parse_dht(seg, huff):
    pos = 0
    n = len(seg)
    while pos + 17 <= n:
        tc_th = seg[pos]
        counts = list(seg[pos + 1:pos + 17])
        total = sum(counts)
        values = list(seg[pos + 17:pos + 17 + total])
        pos += 17 + total
        huff[(tc_th >> 4, tc_th & 15)] = _build_huff(counts, values)


def _parse_sof(seg):
    precision = seg[0]
    h = (seg[1] << 8) | seg[2]
    w = (seg[3] << 8) | seg[4]
    nc = seg[5]
    comps = []
    for k in range(nc):
        comps.append({
            "id": seg[6 + 3 * k],
            "h": seg[7 + 3 * k] >> 4,
            "v": seg[7 + 3 * k] & 15,
            "tq": seg[8 + 3 * k],
        })
    return {"w": w, "h": h, "precision": precision, "comps": comps}


def decode_jpeg(data):
    if data[:2] != b"\xff\xd8":
        raise ValueError("not a JPEG (missing SOI)")
    i = 2
    n = len(data)
    qt = {}
    huff = {}
    frame = None
    restart_interval = 0
    while i < n:
        if data[i] != 0xFF:
            i += 1
            continue
        while i < n and data[i] == 0xFF:
            i += 1
        if i >= n:
            break
        marker = data[i]
        i += 1
        if marker == 0xD9:  # EOI
            break
        if marker in (0x01, 0xD8) or 0xD0 <= marker <= 0xD7:
            continue
        if i + 2 > n:
            break
        length = (data[i] << 8) | data[i + 1]
        seg = data[i + 2:i + length]
        i += length
        if marker == 0xDB:
            _parse_dqt(seg, qt)
        elif marker == 0xC4:
            _parse_dht(seg, huff)
        elif marker in (0xC0, 0xC1):
            frame = _parse_sof(seg)
        elif marker in (0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB,
                        0xCD, 0xCE, 0xCF):
            raise ValueError("progressive/lossless/arithmetic JPEG is not "
                             "supported by the stdlib decoder (code 0x%02X)" % marker)
        elif marker == 0xDD:
            restart_interval = (seg[0] << 8) | seg[1]
        elif marker == 0xDA:
            return _decode_scan(data, i, seg, frame, qt, huff, restart_interval)
    raise ValueError("JPEG has no scan (SOS)")


def _decode_scan(data, scan_start, sos, frame, qt, huff, restart_interval):
    if frame is None:
        raise ValueError("JPEG scan before frame header")
    if frame["precision"] != 8:
        raise ValueError("only 8-bit JPEG precision is supported")
    w, h = frame["w"], frame["h"]
    if w <= 0 or h <= 0:
        raise ValueError("bad JPEG dimensions")
    max_h = max(c["h"] for c in frame["comps"])
    max_v = max(c["v"] for c in frame["comps"])
    if max_h <= 0 or max_v <= 0 or max_h > 4 or max_v > 4:
        raise ValueError("unsupported JPEG sampling factors")
    # scan components must cover the frame's components (baseline single scan)
    ns = sos[0]
    scan_comps = []
    for k in range(ns):
        cid = sos[1 + 2 * k]
        sel = sos[2 + 2 * k]
        comp = next((c for c in frame["comps"] if c["id"] == cid), None)
        if comp is None:
            raise ValueError("SOS component id not in frame")
        scan_comps.append((comp, sel >> 4, sel & 15))
    if ns != len(frame["comps"]):
        raise ValueError("non-interleaved JPEG scans are not supported")
    for comp in frame["comps"]:
        if comp["tq"] not in qt:
            raise ValueError("missing JPEG quantisation table")
    mcu_w = 8 * max_h
    mcu_h = 8 * max_v
    mcus_x = (w + mcu_w - 1) // mcu_w
    mcus_y = (h + mcu_h - 1) // mcu_h
    planes = []
    for comp, dct, act in scan_comps:
        if (0, dct) not in huff or (1, act) not in huff:
            raise ValueError("missing JPEG Huffman table")
        blocks_x = (w * comp["h"] + max_h * 8 - 1) // (max_h * 8)
        blocks_y = (h * comp["v"] + max_v * 8 - 1) // (max_v * 8)
        planes.append({
            "comp": comp, "dct": huff[(0, dct)], "act": huff[(1, act)],
            "bx": blocks_x, "by": blocks_y,
            "pw": blocks_x * 8, "ph": blocks_y * 8,
            "plane": bytearray(blocks_x * 8 * blocks_y * 8),
            "pred": 0, "qt": qt[comp["tq"]],
        })
    scan_bytes, rsts, end_pos = _clean_scan(data, scan_start)
    br = _BitReader(scan_bytes)
    zz = ZIGZAG
    mcu_count = 0
    rst_idx = 0
    for my in range(mcus_y):
        for mx in range(mcus_x):
            if restart_interval and mcu_count and mcu_count % restart_interval == 0:
                for pl in planes:
                    pl["pred"] = 0
                if rst_idx < len(rsts):
                    br.seek(rsts[rst_idx])
                    rst_idx += 1
                else:
                    # no marker present: byte-align the reader instead
                    br.bitcnt -= br.bitcnt % 8
            for pl in planes:
                comp = pl["comp"]
                plane = pl["plane"]
                pw = pl["pw"]
                qtab = pl["qt"]
                huff_dc = pl["dct"]
                huff_ac = pl["act"]
                for vv in range(comp["v"]):
                    by = my * comp["v"] + vv
                    if by >= pl["by"]:
                        continue
                    for hh in range(comp["h"]):
                        bx = mx * comp["h"] + hh
                        if bx >= pl["bx"]:
                            continue
                        # decode one block
                        s = _decode_huff(br, huff_dc)
                        diff = _receive_extend(br, s) if s else 0
                        pl["pred"] += diff
                        pred = pl["pred"]
                        coef = [0] * 64
                        coef[0] = pred * qtab[0]
                        k = 1
                        while k < 64:
                            rs = _decode_huff(br, huff_ac)
                            r = rs >> 4
                            ssz = rs & 15
                            if ssz == 0:
                                if r == 15:
                                    k += 16
                                    continue
                                break
                            k += r
                            if k >= 64:
                                break
                            coef[zz[k]] = _receive_extend(br, ssz) * qtab[k]
                            k += 1
                        _idct_into(coef, plane, pw, bx, by)
            mcu_count += 1
    # colour convert
    ycomp = planes[0]
    yplane = ycomp["plane"]
    ypw = ycomp["pw"]
    if len(planes) == 1:
        rgb = bytearray(w * h * 3)
        for y in range(h):
            row_y = y * ypw
            base = y * w * 3
            for x in range(w):
                v = yplane[row_y + x]
                rgb[base + 3 * x] = v
                rgb[base + 3 * x + 1] = v
                rgb[base + 3 * x + 2] = v
        return w, h, rgb
    cbpl, crpl = planes[1], planes[2]
    cbplane, crplane = cbpl["plane"], crpl["plane"]
    cbpw, crpw = cbpl["pw"], crpl["pw"]
    ch = cbpl["comp"]["h"]
    cv = cbpl["comp"]["v"]
    rh = crpl["comp"]["h"]
    rv = crpl["comp"]["v"]
    rgb = bytearray(w * h * 3)
    for y in range(h):
        yrow = y * ypw
        cbrow = ((y * cv) // max_v) * cbpw
        crrow = ((y * rv) // max_v) * crpw
        base = y * w * 3
        for x in range(w):
            yy = yplane[yrow + x]
            cb = cbplane[cbrow + (x * ch) // max_h] - 128
            cr = crplane[crrow + (x * rh) // max_h] - 128
            r = int(yy + 1.402 * cr + 0.5)
            g = int(yy - 0.344136 * cb - 0.714136 * cr + 0.5)
            b = int(yy + 1.772 * cb + 0.5)
            i = base + 3 * x
            rgb[i] = 0 if r < 0 else (255 if r > 255 else r)
            rgb[i + 1] = 0 if g < 0 else (255 if g > 255 else g)
            rgb[i + 2] = 0 if b < 0 else (255 if b > 255 else b)
    return w, h, rgb


if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]:
        with open(p, "rb") as fh:
            w, h, rgb = decode_jpeg(fh.read())
        print(p, w, h, len(rgb))
