"""Read-only access to the game's tables, converted to JSON from YOUR OWN game files
(research/tools/sbpak.py extract + server/tools/convert_tables.py). Nothing from the game ships with Snowpeak.

Location: env SNOWPEAK_GAMEDATA, default ../research/gamedata/v36_json relative to the server folder.
"""
import json, os, random
from functools import lru_cache

ROOT = os.environ.get('SNOWPEAK_GAMEDATA',
                      os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'research', 'gamedata', 'v36_json'))

OVERRIDES = os.environ.get('SNOWPEAK_OVERRIDES',
                           os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'overrides'))

OVERRIDES_EVENT = os.environ.get('SNOWPEAK_OVERRIDES_EVENT', os.path.join(
    os.environ.get('SNOWPEAK_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data')), 'overrides_event'))

@lru_cache(maxsize=None)
def table(rel):
    """rows of e.g. 'daily/level' (list of dicts). A file in data/overrides (written by our mod-pak tools, e.g.
    build_mall_pak.py) wins over the extracted table, so the server sees the same tables as the modded client; the
    chosen event's re-dated tables (data/overrides_event, tools/build_event_pak.py) win over both."""
    for root in (OVERRIDES_EVENT, OVERRIDES, ROOT):
        p = os.path.join(root, rel + '.json')
        if os.path.exists(p):
            return json.load(open(p, encoding='utf-8'))
    return []

@lru_cache(maxsize=None)
def by_id(rel, key='ID'):
    return {r[key]: r for r in table(rel) if key in r}

# ---------- drops ----------
def _weighted(entries, rng):
    ents = [e for e in entries if isinstance(e, list) and len(e) >= 2 and (e[1] or 0) > 0]
    if not ents:
        return None
    total = sum(e[1] for e in ents)
    x = rng.random() * total
    for e in ents:
        if x < e[1]:
            return e
        x -= e[1]
    return ents[-1]

def roll_drop(drop_id, rng=None):
    """Resolve a drop id (drop/drop -> drop/drop_grop) to a list of (gdpl tuple, count).
    Drop rows: Drop = [[group, ?, multiplier], ...]. Group rows: Grop = entries [gdpl, weight, count, ...];
    RandType 1 = pick one entry by weight per multiplier, 2 = pick a sub-list then draw from it,
    none = grant every entry (count x multiplier). Same rules as MikuSB's RewardManager (MIT)."""
    rng = rng or random
    out = []
    drop = by_id('drop/drop').get(drop_id)
    if not drop:
        return out
    for d in drop.get('Drop', []):
        if len(d) < 3 or not d[0]:
            continue
        grp = by_id('drop/drop_grop').get(d[0])
        if not grp:
            continue
        mult, entries, rt = d[2] or 1, grp.get('Grop', []), grp.get('RandType')
        if rt == 1:
            for _ in range(mult):
                e = _weighted(entries, rng)
                if e and isinstance(e[0], list):
                    out.append((tuple(e[0]), e[2] if len(e) > 2 else 1))
        elif rt == 2:
            sel = _weighted(entries, rng)
            if sel and len(sel) > 2 and isinstance(sel[2], list):
                for _ in range(mult * (sel[0] if isinstance(sel[0], int) else 1)):
                    e = _weighted(sel[2], rng)
                    if e and isinstance(e[0], list):
                        out.append((tuple(e[0]), e[2] if len(e) > 2 else 1))
        else:
            for e in entries:
                if isinstance(e, list) and e and isinstance(e[0], list):
                    out.append((tuple(e[0]), (e[2] if len(e) > 2 else 1) * mult))
    return out

@lru_cache(maxsize=None)
def by_id_gdpl(rel):
    """index an item template table by (Genre, Detail, Particular, Level)"""
    out = {}
    for r in table(rel):
        try:
            out[(int(r['Genre']), int(r['Detail']), int(r['Particular']), int(r['Level']))] = r
        except (KeyError, ValueError, TypeError):
            pass
    return out
