"""Convert extracted Settings tables (tab-separated .txt) to JSON.

usage: python -I convert_tables.py <Settings dir> <out dir>
Each table: line 1 = type row (xxx_<hash> + per-column flags), line 2 = column names, rows follow.
Cells that look like Lua table literals ({1,2,{3}}, {'a',"b"}, {k=v}) become JSON arrays/objects;
integers/floats become numbers; everything else stays a string; empty cells are dropped.
Output keeps the relative path with .json (e.g. item/templates/card.txt -> item/templates/card.json),
an array of row objects. Output is derived game data: local only, never publish.
"""
import json, os, re, sys

NUM = re.compile(r'^-?\d+(\.\d+)?([eE][-+]?\d+)?$')

def scalar(s):
    s = s.strip()
    if NUM.match(s):
        f = float(s)
        return int(f) if f.is_integer() and '.' not in s and 'e' not in s.lower() else f
    if s in ('true', 'false'):
        return s == 'true'
    if len(s) >= 2 and s[0] == s[-1] and s[0] in '\'"':
        return s[1:-1]
    return s

def parse_lua(s):
    """Parse a Lua table literal; returns (value, rest)."""
    s = s.lstrip()
    if s.startswith('{'):
        s = s[1:]
        arr, obj = [], {}
        while True:
            s = s.lstrip()
            if s.startswith('}'):
                return (obj if obj and not arr else (arr if not obj else {**{str(i + 1): v for i, v in enumerate(arr)}, **obj})), s[1:]
            m = re.match(r'(\[?["\']?([A-Za-z_][\w]*|\d+)["\']?\]?)\s*=(?!=)', s)
            key = None
            if m:
                key = m.group(2); s = s[m.end():]
            v, s = parse_lua(s)
            if key is None:
                arr.append(v)
            else:
                obj[key] = v
            s = s.lstrip()
            if s.startswith(',') or s.startswith(';'):
                s = s[1:]
    if s[:1] in '\'"':
        q = s[0]; i = 1
        while i < len(s) and s[i] != q:
            i += 2 if s[i] == '\\' else 1
        return s[1:i], s[i + 1:]
    m = re.match(r'[^,;}]*', s)
    return scalar(m.group(0)), s[m.end():]

def cell(v):
    v = v.strip()
    if not v:
        return None
    if v.startswith('{') and v.endswith('}'):
        try:
            val, rest = parse_lua(v)
            if not rest.strip():
                return val
        except Exception:
            pass
        return v
    return scalar(v)

def convert(src, dst):
    lines = open(src, encoding='utf-8-sig', errors='replace').read().split('\n')
    if len(lines) < 2 or not lines[0].startswith('xxx_'):
        return False
    cols = lines[1].rstrip('\r').split('\t')
    rows = []
    for ln in lines[2:]:
        ln = ln.rstrip('\r')
        if not ln.strip() or ln.startswith('#'):
            continue
        vals = ln.split('\t')
        row = {}
        for c, v in zip(cols, vals):
            if not c:
                continue
            x = cell(v)
            if x is not None:
                row[c] = x
        if row:
            rows.append(row)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    json.dump(rows, open(dst, 'w', encoding='utf-8'), ensure_ascii=False)
    return True

if __name__ == '__main__':
    S, O = sys.argv[1], sys.argv[2]
    n = skipped = 0
    for root, _, files in os.walk(S):
        for f in files:
            if not f.endswith('.txt'):
                continue
            src = os.path.join(root, f)
            rel = os.path.relpath(src, S)
            if convert(src, os.path.join(O, rel[:-4] + '.json')):
                n += 1
            else:
                skipped += 1
    print('converted', n, 'skipped (not a table)', skipped)
