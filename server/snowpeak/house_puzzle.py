"""Dorm jigsaw (House_Request FuncNames, routed from house.py; client House/HousePuzzle.lua, UMG/House/umg_dorm_jigsaw*,
tables house/puzzle/clips, house/puzzle/puzzle_map, house/PuzzleMessage, house/BuyPuzzleRefreshPrice).

Group 101 from 3000: 30 + clip owned parts (bits 0-14 found, 15-30 from friends; placed parts stay counted until the
map is handed in), string 61 the board (JSON [{Pos = x*10 + y, ClipId, RotId}]), 62 current map (0 = none left this
week), 63 maps left after the current one, 64 its message (PuzzleMessage Index), 65 first map given, 67 that map,
166 wish part set today, 167 wish part - 1, 168 free rebuilds left, 169 free rebuilds given, 173 analyses bought this
week. A piece covers (x + StartOffset[1] + j - 1, y + StartOffset[2] + i - 1) for every 1 in ClipInfo[i][j]; a map
has cells 0..MapSize on both axes, MapInfo[y + 1] lists its blocked x. Handing in pays each PercentReward row
min(N, ceil(filled / cells * N)), every CompleteReward row on a full board and SpReward per special piece (what the
client shows), spends the placed parts and moves to the next map. Five parts of the giftable kinds (CanGC) make one
part 9. Weekly (Monday 04:00): 2 maps (MAPS_PER_WEEK) and 2 free rebuilds, bought analyses cleared; daily: the wish
choice. Maps are drawn by Weight among those whose MinLevel..MaxLevel holds the dorm level (3100 bits 0-10); the
first map is the smallest level-1 one.
"""
import json, math, random
from . import clock, gamedata
from .house import GID, INFO, CLIPS, CLIP_MAX, GOLD_SID, _get, _set, _int, _bits, _put_bits, _cash, _add_cash, \
    _clip_total, _add_clip

STATE, MAP, LEFT, MSG, FIRST, FIRST_MAP = 61, 62, 63, 64, 65, 67
WISH_SET, WISH, FREE, FREE_GIVEN, BOUGHT, LEVEL = 166, 167, 168, 169, 173, 100
MAPS_PER_WEEK, FREE_PER_WEEK, TRADE_IN, TRADE_CLIP = 2, 2, 5, 9

def _maps():
    return {int(r['MapId']): r for r in gamedata.table('house/puzzle/puzzle_map')}

def _pieces():
    return {(int(r['ClipId']), int(r['RoaId'])): r for r in gamedata.table('house/puzzle/clips')}

def _level(ctx):
    return max(1, _bits(_get(ctx, INFO + LEVEL), 0, 11))

def _draw_map(ctx, rng, avoid=0):
    lv, maps = _level(ctx), _maps()
    pool = [r for r in maps.values() if int(r.get('MinLevel') or 0) <= lv <= int(r.get('MaxLevel') or 999)]
    pool = [r for r in pool if int(r['MapId']) != avoid] or pool or list(maps.values())
    return int(rng.choices(pool, weights=[max(1, int(r.get('Weight') or 1)) for r in pool])[0]['MapId'])

def _state(ctx):
    try:
        v = json.loads(ctx.account.get_str_attr(GID, INFO + STATE) or '[]')
    except ValueError:
        v = []
    return v if isinstance(v, list) else []

def _put_state(ctx, st):
    s = json.dumps(st, separators=(',', ':'))
    ctx.account.set_str_attr(GID, INFO + STATE, s); ctx.sync.str_attr(GID, INFO + STATE, s); ctx.dirty = True

def _new_map(ctx, rng, avoid=0):
    _set(ctx, INFO + MAP, _draw_map(ctx, rng, avoid))
    msgs = [int(r['Index']) for r in gamedata.table('house/PuzzleMessage')]
    if msgs:
        _set(ctx, INFO + MSG, rng.choice(msgs))
    _put_state(ctx, [])

def _owned(ctx, clip):
    v = _get(ctx, INFO + CLIPS + clip)
    return _bits(v, 0, 15) + _bits(v, 15, 16)

def _spend(ctx, clip, n):
    sid = INFO + CLIPS + clip
    v = _get(ctx, sid)
    friend = min(n, _bits(v, 15, 16)); found = min(n - friend, _bits(v, 0, 15))
    _set(ctx, sid, _put_bits(_put_bits(v, 15, 16, _bits(v, 15, 16) - friend), 0, 15, _bits(v, 0, 15) - found))

def _check(ctx, st):
    """(filled cells, all cells, placed parts per clip) for a valid board, else None."""
    m = _maps().get(_get(ctx, INFO + MAP))
    if not m or not isinstance(st, list):
        return None
    w, h = [int(x) for x in (m.get('MapSize') or [0, 0])[:2]]
    info = m.get('MapInfo') or []
    blocked = {(int(x), y) for y in range(h + 1) for x in (info[y] if y < len(info) and isinstance(info[y], list) else [])}
    cells = (w + 1) * (h + 1) - len(blocked)
    used, placed, pieces = set(), {}, _pieces()
    for p in st:
        if not isinstance(p, dict):
            return None
        clip, rot, pos = _int(p, 'ClipId'), _int(p, 'RotId'), _int(p, 'Pos')
        row = pieces.get((clip, rot))
        if not row:
            return None
        off = row.get('StartOffset') or [0, 0]
        sx, sy = pos // 10 + int(off[0]), pos % 10 + int(off[1])
        for i, line in enumerate(row.get('ClipInfo') or []):
            for j, c in enumerate(line):
                if int(c) != 1:
                    continue
                cell = (sx + j, sy + i)
                if not (0 <= cell[0] <= w and 0 <= cell[1] <= h) or cell in blocked or cell in used:
                    return None
                used.add(cell)
        placed[clip] = placed.get(clip, 0) + 1
    if any(_owned(ctx, c) < n for c, n in placed.items()):
        return None
    return len(used), cells, placed

def _save(ctx, a):
    st = a.get('MapState')
    if _check(ctx, st) is not None:
        _put_state(ctx, st)
    ctx.reply_api = False
    return {}

def _reward(ctx, a):
    st = a.get('MapState') if isinstance(a.get('MapState'), list) else _state(ctx)
    chk = _check(ctx, st)
    m = _maps().get(_get(ctx, INFO + MAP))
    if not chk or not chk[2] or not m:
        return {'bSuccess': False}
    filled, cells, placed = chk
    got = {}
    for r in m.get('PercentReward') or []:
        n = min(int(r[4]), math.ceil(filled / max(1, cells) * int(r[4])))
        got[tuple(r[:4])] = got.get(tuple(r[:4]), 0) + n
    if filled >= cells:
        for r in m.get('CompleteReward') or []:
            got[tuple(r[:4])] = got.get(tuple(r[:4]), 0) + int(r[4])
    pieces = _pieces()
    for p in st:
        row = pieces.get((_int(p, 'ClipId'), _int(p, 'RotId'))) or {}
        if int(row.get('IsSp') or 0):
            for r in row.get('SpReward') or []:
                got[tuple(r[:4])] = got.get(tuple(r[:4]), 0) + int(r[4])
    from . import rewards
    for g, n in got.items():
        if n > 0:
            rewards.grant(ctx, g, n)
    for clip, n in placed.items():
        _spend(ctx, clip, n)
    rng = random.Random()
    if _get(ctx, INFO + LEFT) > 0:
        _set(ctx, INFO + LEFT, _get(ctx, INFO + LEFT) - 1)
        _new_map(ctx, rng, _get(ctx, INFO + MAP))
    else:
        _set(ctx, INFO + MAP, 0); _put_state(ctx, [])
    return {'tbReward': [[*g, n] for g, n in got.items() if n > 0]}

def _free_refresh(ctx, a):
    if _get(ctx, INFO + FREE) <= 0 or not _get(ctx, INFO + MAP):
        return {'bSuccess': False}
    _set(ctx, INFO + FREE, _get(ctx, INFO + FREE) - 1)
    _new_map(ctx, random.Random(), _get(ctx, INFO + MAP))
    return {}

def _buy_refresh(ctx, a):
    prices = sorted(gamedata.table('house/BuyPuzzleRefreshPrice'), key=lambda r: int(r['Index']))
    n = _get(ctx, INFO + BOUGHT)
    if n >= len(prices):
        return {'bSuccess': False}
    price = int(prices[n].get('Price') or 0)
    if _cash(ctx, GOLD_SID) < price:
        return {'bSuccess': False}
    _add_cash(ctx, GOLD_SID, -price)
    _set(ctx, INFO + BOUGHT, n + 1)
    if _get(ctx, INFO + MAP):
        _set(ctx, INFO + LEFT, _get(ctx, INFO + LEFT) + 1)
    else:
        _new_map(ctx, random.Random())
    return {}

def _exchange(ctx, a):
    tradable = {int(r['ClipId']) for r in gamedata.table('house/puzzle/clips') if int(r.get('CanGC') or 0)}
    placed = {}
    for p in _state(ctx):
        if isinstance(p, dict):
            placed[_int(p, 'ClipId')] = placed.get(_int(p, 'ClipId'), 0) + 1
    want = []
    for e in a.get('tbIndex') or []:
        if isinstance(e, dict):
            clip, n = _int(e, 'ClipId'), _int(e, 'Num')
            if clip in tradable and n > 0:
                want.append([clip, min(n, max(0, _owned(ctx, clip) - placed.get(clip, 0)))])
    give = sum(n for _, n in want) // TRADE_IN
    if not give:
        return {'GiveNum': 0}
    left = give * TRADE_IN
    for e in want:
        k = min(e[1], left)
        if k:
            _spend(ctx, e[0], k); left -= k
    _add_clip(ctx, TRADE_CLIP, give)
    return {'GiveNum': give}

def _wish(ctx, a):
    clip = _int(a, 'WishClipId')
    if clip <= 0 or _get(ctx, INFO + WISH_SET):
        return {'bSuccess': False}
    _set(ctx, INFO + WISH, clip - 1); _set(ctx, INFO + WISH_SET, 1)
    return {}

def on_login(ctx):
    """First map and free rebuilds for a new dorm, then the weekly and daily resets."""
    acc, rng = ctx.account, random.Random()
    if not _get(ctx, INFO + FIRST):
        maps = _maps()
        first = min((r for r in maps.values() if int(r.get('MinLevel') or 0) <= 1),
                    key=lambda r: (int(r.get('MaxLevel') or 99), r['MapSize'][0] * r['MapSize'][1]), default=None)
        _set(ctx, INFO + FIRST, 1)
        if first:
            _set(ctx, INFO + MAP, int(first['MapId'])); _set(ctx, INFO + FIRST_MAP, int(first['MapId']))
            _set(ctx, INFO + LEFT, MAPS_PER_WEEK)
            msgs = [int(r['Index']) for r in gamedata.table('house/PuzzleMessage')]
            if msgs:
                _set(ctx, INFO + MSG, rng.choice(msgs))
            _put_state(ctx, [])
    if not _get(ctx, INFO + FREE_GIVEN):
        _set(ctx, INFO + FREE, FREE_PER_WEEK); _set(ctx, INFO + FREE_GIVEN, 1)
    t = clock.dt(clock.now() - 4 * 3600)
    day, week = t.date().toordinal(), t.date().toordinal() - t.weekday()
    if acc.p.get('HousePuzzleDay') != day:
        acc.p['HousePuzzleDay'] = day; ctx.dirty = True
        _set(ctx, INFO + WISH_SET, 0)
    if acc.p.get('HousePuzzleWeek') != week:
        if acc.p.get('HousePuzzleWeek') is not None:
            _set(ctx, INFO + LEFT, max(_get(ctx, INFO + LEFT), MAPS_PER_WEEK - (1 if _get(ctx, INFO + MAP) else 0)))
            _set(ctx, INFO + FREE, max(_get(ctx, INFO + FREE), FREE_PER_WEEK))
            _set(ctx, INFO + BOUGHT, 0)
            if not _get(ctx, INFO + MAP):
                _set(ctx, INFO + LEFT, _get(ctx, INFO + LEFT) - 1)
                _new_map(ctx, rng)
        acc.p['HousePuzzleWeek'] = week; ctx.dirty = True

ACTIONS = {
    'SavePuzzleMapState': _save, 'GetPuzzleMapReward': _reward, 'FreeRefreshMap': _free_refresh,
    'BuyRefreshMapTimes': _buy_refresh, 'ExchangeClip': _exchange, 'SetWishClipId': _wish,
}
