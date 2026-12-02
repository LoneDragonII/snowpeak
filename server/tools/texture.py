"""Cooked UE 4.26 Texture2D (.uexp with the mips inline) to RGBA, and RGBA to PNG, with no image library.

find_mips: the platform data starts with SizeX, SizeY, slices, then the pixel format as an FString ("PF_DXT5"...),
the first mip index, the mip count, and per mip a cooked flag (int32) and a bulk-data header (flags, element count,
size on disk, offset) with
the data inline when the payload is inline, followed by the mip's SizeX, SizeY, SizeZ. Supported formats: PF_DXT1,
PF_DXT5, PF_BC7 (common modes decoded in full), PF_B8G8R8A8. Used by tools/build_event_art.py.
"""
import re, struct, zlib

FORMATS = (b'PF_DXT1', b'PF_DXT5', b'PF_BC7', b'PF_B8G8R8A8', b'PF_BC5', b'PF_BC4')

def find_mips(uexp):
    """[(width, height, format, data)] of the mips stored inline, largest first; [] if none."""
    out = []
    for m in re.finditer(rb'(PF_[A-Z0-9_]+)\x00', uexp):
        fmt = m.group(1)
        if fmt not in FORMATS:
            continue
        p = m.end()
        try:
            first, count = struct.unpack_from('<ii', uexp, p)
        except struct.error:
            continue
        p += 8
        if not 0 < count < 16:
            continue
        for _ in range(count):
            if p + 24 > len(uexp):
                break
            flags, elems, size = struct.unpack_from('<Iii', uexp, p)
            if elems != size:
                p += 4
                flags, elems, size = struct.unpack_from('<Iii', uexp, p)
                if elems != size:
                    break
            off, = struct.unpack_from('<q', uexp, p + 12)
            p += 20
            if size <= 0 or p + size > len(uexp):
                break
            data = uexp[p:p + size]
            p += size
            w, h, d = struct.unpack_from('<iii', uexp, p)
            p += 12
            if w > 0 and h > 0:
                out.append((w, h, fmt.decode(), data))
        if out:
            return out
    return out

def _rgb565(c):
    r, g, b = (c >> 11) & 31, (c >> 5) & 63, c & 31
    return (r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2)

def _color_block(blk, rgba, w, bx, by, dxt1):
    c0, c1, bits = struct.unpack_from('<HHI', blk, 0)
    a, b = _rgb565(c0), _rgb565(c1)
    if c0 > c1 or not dxt1:
        pal = [a + (255,), b + (255,), tuple((2 * x + y) // 3 for x, y in zip(a, b)) + (255,),
               tuple((x + 2 * y) // 3 for x, y in zip(a, b)) + (255,)]
    else:
        pal = [a + (255,), b + (255,), tuple((x + y) // 2 for x, y in zip(a, b)) + (255,), (0, 0, 0, 0)]
    for i in range(16):
        x, y = bx + (i & 3), by + (i >> 2)
        if x < w and (y * w + x) * 4 < len(rgba):
            o = (y * w + x) * 4
            rgba[o:o + 4] = bytes(pal[(bits >> (2 * i)) & 3])

def _alpha_block(blk, rgba, w, bx, by):
    a0, a1 = blk[0], blk[1]
    bits = int.from_bytes(blk[2:8], 'little')
    if a0 > a1:
        pal = [a0, a1] + [((6 - i) * a0 + (1 + i) * a1) // 7 for i in range(6)]
    else:
        pal = [a0, a1] + [((4 - i) * a0 + (1 + i) * a1) // 5 for i in range(4)] + [0, 255]
    for i in range(16):
        x, y = bx + (i & 3), by + (i >> 2)
        if x < w and (y * w + x) * 4 + 3 < len(rgba):
            rgba[(y * w + x) * 4 + 3] = pal[(bits >> (3 * i)) & 7]

_BC7_W2 = [0, 21, 43, 64]
_BC7_W3 = [0, 9, 18, 27, 37, 46, 55, 64]
_BC7_W4 = [0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64]
_P2 = [0xcccc, 0x8888, 0xeeee, 0xecc8, 0xc880, 0xfeec, 0xfec8, 0xec80, 0xc800, 0xffec, 0xfe80, 0xe800, 0xffe8, 0xff00,
       0xfff0, 0xf000, 0xf710, 0x008e, 0x7100, 0x08ce, 0x008c, 0x7310, 0x3100, 0x8cce, 0x088c, 0x3110, 0x6666, 0x366c,
       0x17e8, 0x0ff0, 0x718e, 0x399c, 0xaaaa, 0xf0f0, 0x5a5a, 0x33cc, 0x3c3c, 0x55aa, 0x9696, 0xa55a, 0x73ce, 0x13c8,
       0x324c, 0x3bdc, 0x6996, 0xc33c, 0x9966, 0x0660, 0x0272, 0x04e4, 0x4e40, 0x2720, 0xc936, 0x936c, 0x39c6, 0x639c,
       0x9336, 0x9cc6, 0x817e, 0xe718, 0xccf0, 0x0fcc, 0x7744, 0xee22]
_A2 = [15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 2, 8, 2, 2, 8, 8, 15, 2, 8, 2, 2, 8, 8, 2, 2,
       15, 15, 6, 8, 2, 8, 15, 15, 2, 8, 2, 2, 2, 15, 15, 6, 6, 2, 6, 8, 15, 15, 2, 2, 15, 15, 15, 15, 15, 2, 2, 15]

def _bc7_block(blk):
    """16 RGBA pixels of one BC7 block (modes 1, 5, 6 and the single-subset ones; others come back grey)."""
    v = int.from_bytes(blk, 'little')
    mode = (v & -v).bit_length() - 1 if v else 8
    pos = [mode + 1]
    def take(n):
        x = (v >> pos[0]) & ((1 << n) - 1); pos[0] += n; return x
    def interp(e0, e1, wt):
        return (e0 * (64 - wt) + e1 * wt + 32) >> 6
    if mode == 6:
        r = [take(7), take(7)]; g = [take(7), take(7)]; b = [take(7), take(7)]; a = [take(7), take(7)]
        p = [take(1), take(1)]
        ends = [[(c[i] << 1 | p[i]) for c in (r, g, b, a)] for i in range(2)]
        idx = [take(3)] + [take(4) for _ in range(15)]
        return [tuple(interp(ends[0][k], ends[1][k], _BC7_W4[i]) for k in range(4)) for i in idx]
    if mode == 5:
        rot = take(2)
        r = [take(7), take(7)]; g = [take(7), take(7)]; b = [take(7), take(7)]; a = [take(8), take(8)]
        cols = [[(c[i] << 1 | c[i] >> 6) for c in (r, g, b)] for i in range(2)]
        ci = [take(1)] + [take(2) for _ in range(15)]
        ai = [take(1)] + [take(2) for _ in range(15)]
        out = []
        for i in range(16):
            px = [interp(cols[0][k], cols[1][k], _BC7_W2[ci[i]]) for k in range(3)] + [interp(a[0], a[1], _BC7_W2[ai[i]])]
            if rot:
                px[3], px[rot - 1] = px[rot - 1], px[3]
            out.append(tuple(px))
        return out
    if mode == 1:
        part = take(6)
        r = [take(6) for _ in range(4)]; g = [take(6) for _ in range(4)]; b = [take(6) for _ in range(4)]
        p = [take(1), take(1)]
        ends = [[((c[e] << 2) | (p[e // 2] << 1)) for c in (r, g, b)] for e in range(4)]
        ends = [[x | x >> 7 for x in e] for e in ends]
        mask = _P2[part]
        idx = []
        for i in range(16):
            anchor = i == 0 or i == _A2[part]
            idx.append(take(2 if anchor else 3))
        out = []
        for i in range(16):
            s = (mask >> i) & 1
            e0, e1 = ends[2 * s], ends[2 * s + 1]
            out.append(tuple(interp(e0[k], e1[k], _BC7_W3[idx[i]]) for k in range(3)) + (255,))
        return out
    return [(128, 128, 128, 255)] * 16

def decode(w, h, fmt, data):
    rgba = bytearray(w * h * 4)
    if fmt == 'PF_B8G8R8A8':
        for i in range(w * h):
            b, g, r, a = data[i * 4:i * 4 + 4]
            rgba[i * 4:i * 4 + 4] = bytes((r, g, b, a))
        return bytes(rgba)
    bw, bh = (w + 3) // 4, (h + 3) // 4
    size = 8 if fmt == 'PF_DXT1' else 16
    for by in range(bh):
        for bx in range(bw):
            blk = data[(by * bw + bx) * size:(by * bw + bx + 1) * size]
            if len(blk) < size:
                continue
            if fmt == 'PF_DXT1':
                _color_block(blk, rgba, w, bx * 4, by * 4, True)
            elif fmt == 'PF_DXT5':
                _color_block(blk[8:], rgba, w, bx * 4, by * 4, False)
                _alpha_block(blk, rgba, w, bx * 4, by * 4)
            elif fmt == 'PF_BC7':
                px = _bc7_block(blk)
                for i in range(16):
                    x, y = bx * 4 + (i & 3), by * 4 + (i >> 2)
                    if x < w and y < h:
                        rgba[(y * w + x) * 4:(y * w + x) * 4 + 4] = bytes(px[i])
    return bytes(rgba)

def png(w, h, rgba):
    raw = b''.join(b'\x00' + rgba[y * w * 4:(y + 1) * w * 4] for y in range(h))
    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b''))
