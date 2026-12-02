"""Schema-less protobuf dump (like protoc --decode_raw) with field statistics.

usage: python -I pbdump.py <file.bin> [maxdepth] [maxrepeat]
"""
import sys

def varint(b, i):
    r = s = 0
    while True:
        c = b[i]; i += 1
        r |= (c & 0x7f) << s; s += 7
        if c < 0x80:
            return r, i

def parse(b):
    """Return list of (field, wiretype, value) or None if b is not a clean message."""
    i, out = 0, []
    try:
        while i < len(b):
            key, i = varint(b, i)
            f, wt = key >> 3, key & 7
            if f == 0 or f > 100000:
                return None
            if wt == 0:
                v, i = varint(b, i)
            elif wt == 2:
                ln, i = varint(b, i)
                if i + ln > len(b):
                    return None
                v = b[i:i+ln]; i += ln
            elif wt == 5:
                v = int.from_bytes(b[i:i+4], 'little'); i += 4
            elif wt == 1:
                v = int.from_bytes(b[i:i+8], 'little'); i += 8
            else:
                return None
            out.append((f, wt, v))
    except IndexError:
        return None
    return out if i == len(b) else None

def show(b, depth, maxdepth, maxrep, ind=''):
    msg = parse(b)
    counts = {}
    for f, wt, v in msg:
        counts[f] = counts.get(f, 0) + 1
        if counts[f] > maxrep:
            if counts[f] == maxrep + 1:
                print(f'{ind}{f}: ... (more)')
            continue
        if wt == 2:
            txt = None
            try:
                t = v.decode('utf-8')
                if all(c.isprintable() or c in '\r\n\t' for c in t):
                    txt = t
            except UnicodeDecodeError:
                pass
            sub = parse(v) if v else None
            if sub and depth < maxdepth and (txt is None or len(sub) > 1 and not txt.isascii()):
                print(f'{ind}{f} {{  # {len(v)} bytes')
                show(v, depth + 1, maxdepth, maxrep, ind + '  ')
                print(f'{ind}}}')
            elif txt is not None:
                print(f'{ind}{f}: "{txt[:150]}"' + (f' ...({len(txt)})' if len(txt) > 150 else ''))
            else:
                print(f'{ind}{f}: <{len(v)} bytes> {v[:24].hex()}')
        else:
            print(f'{ind}{f}: {v}')
    tot = {f: c for f, c in counts.items() if c > maxrep}
    if tot:
        print(f'{ind}# repeat counts: {tot}')

b = open(sys.argv[1], 'rb').read()
show(b, 0, int(sys.argv[2]) if len(sys.argv) > 2 else 3, int(sys.argv[3]) if len(sys.argv) > 3 else 3)
