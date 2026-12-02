"""Decode a login response (5200 op 0x0002 body, zlib already removed) into JSON + a summary.

usage: python -I decode_account.py <login_response_op2.bin> <out_dir> <label>
writes <out_dir>/account_state_<label>.json and <out_dir>/account_summary_<label>.md

Field meanings come from cross-referencing captures (see research/account/README.md).
Anything marked (?) is a guess.
"""
import json, os, sys
from collections import Counter, defaultdict

def varint(b, i):
    r = s = 0
    while True:
        c = b[i]; i += 1
        r |= (c & 0x7f) << s; s += 7
        if c < 0x80:
            return r, i

def parse(b):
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
            out.append((f, v))
    except IndexError:
        return None
    return out if i == len(b) else None

def text(v):
    try:
        t = v.decode('utf-8')
        return t if t.isprintable() else None
    except UnicodeDecodeError:
        return None

def deep(v):
    """Generic: bytes -> nested {field: value or [values]} / string / hex."""
    if not isinstance(v, bytes):
        return v
    t = text(v)
    if t is not None and (not t or t[0] in '{["' or t.isascii() and len(t) > 3 and all(c.isalnum() or c in '_.-:/ ' for c in t)):
        try:
            return json.loads(t) if t[:1] in '{[' else t
        except ValueError:
            return t
    m = parse(v)
    if m:
        d = {}
        for f, x in m:
            d.setdefault(str(f), []).append(deep(x))
        return {k: (x[0] if len(x) == 1 else x) for k, x in d.items()}
    return t if t is not None else {'hex': v.hex()}

def gdpl(x):
    # packed as L<<48 | P<<32 | D<<16 | G ; returned in the game's [G,D,P,L] order
    return [x & 0xffff, (x >> 16) & 0xffff, (x >> 32) & 0xffff, x >> 48]

GENRE = {1: 'character', 2: 'weapon', 3: 'logistics(support)', 4: 'consumable(?)', 5: 'material(?)', 6: 'weapon part', 7: 'outfit(skin)', 17: 'weapon skin'}
CHAR_SLOTS = {1: 'logistics_1', 2: 'logistics_2', 3: 'logistics_3', 4: 'weapon', 5: 'outfit', 6: 'weapon skin', 7: 'slot7_flag(?)'}

src, outdir, label = sys.argv[1], sys.argv[2], sys.argv[3]
raw = open(src, 'rb').read()
top = parse(raw)
pl = parse([v for f, v in top if f == 2][0])

state = {'source': os.path.basename(src), 'label': label,
         'session_id(?)': text([v for f, v in top if f == 1][0]),
         'top_scalars': {str(f): v for f, v in top if f not in (1, 2, 8)},
         'server_switches': {deep(v)['1']: deep(v).get('2') for f, v in top if f == 8},
         'player': {}, 'items': [], 'attributes': {}, 'teams': [], 'shop_buy_records': {},
         'timed_entries_f50(?)': [], 'orders_f60': [], 'other': defaultdict(list)}

NAMES = {1: 'uid', 2: 'account', 3: 'sdk', 4: 'channel', 5: 'channel2', 11: 'name', 12: 'signature',
         14: 'f14(level-cap? 100)', 16: 'f16(?)', 18: 'f18(?)', 31: 'created_ts(?)', 32: 'last_login_ts(?)',
         33: 'f33_ts(?)', 41: 'f41(?)', 49: 'f49(?)', 51: 'f51_ts(?)', 52: 'f52(?)', 97: 'f97(?)'}
for f, v in pl:
    if f == 42:
        d = defaultdict(list)
        for ff, vv in parse(v):
            d[ff].append(vv)
        it = {'id': d[1][0], 'gdpl': gdpl(d[2][0]), 'count': d.get(3, [None])[0], 'flags(?)': d.get(4, [None])[0]}
        if 5 in d: it['acquired_ts(?)'] = d[5][0]
        if 7 in d:
            it['ext'] = deep(d[7][0])
            # Enhance (MikuSB proto): 1 Level, 2 Exp, 3 Break, 4 Evolue, 5 Trust, 6 ProLevel,
            # 11 Spines and 12 Affixs are packed repeated varints -> decode them as int lists
            if isinstance(it['ext'], dict):
                for ff, vv in parse(d[7][0]) or []:
                    if ff in (11, 12) and isinstance(vv, bytes):
                        out, i = [], 0
                        while i < len(vv):
                            x, i = varint(vv, i); out.append(x)
                        it['ext'][str(ff)] = out
        if 8 in d:
            it['slots'] = {}
            for s in d[8]:
                sd = dict(parse(s))
                it['slots'][str(sd.get(1, 0))] = sd.get(2, 0)
        for ff in d:
            if ff not in (1, 2, 3, 4, 5, 7, 8):
                it[f'f{ff}'] = [deep(x) for x in d[ff]]
        state['items'].append(it)
    elif f == 44:
        sd = dict(parse(v))
        k = sd.get(1, 0)
        state['attributes'].setdefault(str(k >> 16), {})[str(k & 0xffff)] = sd.get(2, 0)
    elif f == 43:
        sd = dict(parse(v))
        state['teams'].append({'team': sd.get(1), 'members': [sd.get(i) for i in (3, 4, 5) if sd.get(i)],
                               **{f'f{k}': x for k, x in sd.items() if k not in (1, 3, 4, 5)}})
    elif f == 45:
        sd = dict(parse(v))
        state['shop_buy_records'][str(sd.get(1))] = deep(sd.get(2, b''))
    elif f == 50:
        state['timed_entries_f50(?)'].append(deep(dict(parse(v)).get(2, b'')))
    elif f == 60:
        state['orders_f60'].append(deep(dict(parse(v)).get(2, b'')))
    elif isinstance(v, bytes) and f not in (2, 3, 4, 5, 11, 12):
        state['other'][str(f)].append(deep(v))
    else:
        state['player'][NAMES.get(f, f'f{f}')] = text(v) if isinstance(v, bytes) else v
state['other'] = dict(state['other'])

os.makedirs(outdir, exist_ok=True)
json.dump(state, open(os.path.join(outdir, f'account_state_{label}.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

# ---------- summary ----------
_np = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'gamedata', 'item_names.json')
NAMES_DB = json.load(open(_np, encoding='utf-8')) if os.path.exists(_np) else {}
def nm(g):
    e = NAMES_DB.get(','.join(map(str, g)))
    if not e:
        return ''
    return e['name'] + (f" ({e['title']})" if e.get('title') else '')
items = {it['id']: it for it in state['items']}
by_g = Counter(it['gdpl'][0] for it in state['items'])
L = []
p = state['player']
L.append(f'# Account summary ({label})\n')
L.append(f'Source: `{state["source"]}`. Generated by `research/tools/decode_account.py`. (?) = meaning guessed.\n')
L.append(f'- Name: **{p.get("name")}**, signature "{p.get("signature")}", uid {p.get("uid")} (account id redacted here; it is in the JSON)')
L.append(f'- Item instances: {len(state["items"])}; by genre: ' + ', '.join(f'{GENRE.get(g, "genre " + str(g))} {n}' for g, n in sorted(by_g.items())))
L.append(f'- Attribute entries (progress/flags/counters): {sum(len(x) for x in state["attributes"].values())} in {len(state["attributes"])} groups')
L.append(f'- Teams/presets: {len(state["teams"])}; shop purchase records: {len(state["shop_buy_records"])}; timed entries f50 (?): {len(state["timed_entries_f50(?)"])}; top-up orders f60: {len(state["orders_f60"])}')
L.append(f'- Server switches: {state["server_switches"]}\n')

def desc(iid):
    it = items.get(iid)
    if not it:
        return f'#{iid} (not in inventory)' if iid else '-'
    g = it['gdpl']; e = it.get('ext', {}) if isinstance(it.get('ext'), dict) else {}
    s = f'{nm(g) or "?"} #{iid} [{",".join(map(str, g))}]'
    if 'ext' in it:
        s += ' lv ' + str(e.get('1', '?'))
        if '3' in e: s += f' r{e["3"]}'
    return s

chars = [it for it in state['items'] if it['gdpl'][0] == 1]
L.append(f'## Characters ({len(chars)})\n')
L.append('Character id = [1, D, P, L]: D = character, P = variant. Names from the 3.6 tables (`research/gamedata/item_names.json`). Weapon "rN" = ext f3 (refinement/stars (?)).\n')
L.append('| character | item | [G,D,P,L] | level | breakthrough (f3) | f6 (?) | skills (Spines) | weapon | logistics 1/2/3 | outfit | weapon skin |')
L.append('|---|---|---|---|---|---|---|---|---|---|---|')
for it in sorted(chars, key=lambda x: (-(x.get('ext') or {}).get('1', 0) if isinstance(x.get('ext'), dict) else 0, x['gdpl'])):
    e = it.get('ext') if isinstance(it.get('ext'), dict) else {}
    sl = {int(k): v for k, v in it.get('slots', {}).items()}
    sk = e.get('11'); sk = ','.join(map(str, sk)) if isinstance(sk, list) else sk
    L.append(f'| **{nm(it["gdpl"])}** | {it["id"]} | {",".join(map(str, it["gdpl"]))} | {e.get("1", "")} | {e.get("3", "")} | {e.get("6", "")} | {sk or ""} | '
             f'{desc(sl.get(4))} | {desc(sl.get(1))} / {desc(sl.get(2))} / {desc(sl.get(3))} | {desc(sl.get(5))} | {desc(sl.get(6))} |')

L.append('\n## Teams\n')
for t in state['teams']:
    L.append(f'- team {t["team"]}: ' + ', '.join(desc(m) for m in t['members']))

for g in sorted(by_g):
    if g == 1:
        continue
    grp = [it for it in state['items'] if it['gdpl'][0] == g]
    L.append(f'\n## Genre {g}: {GENRE.get(g, "unknown")} ({len(grp)} instances)\n')
    c = Counter(tuple(it['gdpl']) for it in grp)
    tot = Counter()
    for it in grp:
        tot[tuple(it['gdpl'])] += it['count'] or 0
    L.append('| name | [G,D,P,L] | instances | total count |')
    L.append('|---|---|---|---|')
    for k, n in sorted(c.items()):
        L.append(f'| {nm(k)} | {",".join(map(str, k))} | {n} | {tot[k]} |')

L.append('\n## Attribute groups (group -> number of keys)\n')
L.append(', '.join(f'{g}: {len(v)}' for g, v in sorted(state['attributes'].items(), key=lambda x: int(x[0]))))
open(os.path.join(outdir, f'account_summary_{label}.md'), 'w', encoding='utf-8').write('\n'.join(L) + '\n')
print('items', len(state['items']), 'chars', len(chars), 'genres', dict(by_g))

