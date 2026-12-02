"""Collect every named RPC (op 0x0007 request / 0x03f2 response) from messages.jsonl dumps.

usage: python -I extract_rpcs.py <out.json> <messages.jsonl> [more ...]
Output: {name: [{"src": file, "dir": "C"/"S", "t": seconds, "json": parsed-or-raw}, ...]}
"""
import json, sys
from collections import defaultdict


def varint(b, i):
    r = s = 0
    while True:
        c = b[i]; i += 1
        r |= (c & 0x7f) << s; s += 7
        if c < 0x80:
            return r, i


def fields(b):
    i, out = 0, {}
    while i < len(b):
        key, i = varint(b, i)
        f, wt = key >> 3, key & 7
        if wt == 0:
            v, i = varint(b, i)
        elif wt == 2:
            ln, i = varint(b, i); v = b[i:i+ln]; i += ln
        elif wt == 5:
            v = b[i:i+4]; i += 4
        elif wt == 1:
            v = b[i:i+8]; i += 8
        else:
            break
        out.setdefault(f, v)
    return out


res = defaultdict(list)
for path in sys.argv[2:]:
    for line in open(path, encoding='utf-8'):
        m = json.loads(line)
        if m['op'] not in (0x0007, 0x03f2):
            continue
        try:
            fl = fields(bytes.fromhex(m['body_hex']))
            name = fl[1].decode()
            raw = fl.get(2, b'').decode('utf-8', 'replace')
        except Exception:
            continue
        try:
            val = json.loads(raw) if raw else None
        except Exception:
            val = raw
        res[name].append({'src': path, 'dir': m['dir'], 't': round(m['t'], 2), 'json': val})

json.dump(res, open(sys.argv[1], 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(len(res), 'rpc names;', sum(map(len, res.values())), 'messages')
