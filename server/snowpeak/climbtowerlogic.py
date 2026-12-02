"""The permanent challenge tower (Challenge/Tower/ClimbTower.lua), attribute group 3 (sid 1 = the period's
challenge/climbtower/climb_tower_time ID; a new ID resets the progress).
Periods run half a month (the 1st and the 16th, 04:00 game time) like the official ones. Once the table's own
periods are over (January 2027), every half month gets one of the past periods (its layers, second-area levels and
buff) in a shuffled order per cycle through all of them, never the same twice in a row and the same for every
launch; ClimbTowerLogic_CheckCycleLevel sends that half month's dates with it."""
import random
from . import clock, gamedata, rewards
from .handlers import rpc, GID_PASS

GID, S_TIME, S_PROG1, S_PROG2, S_DIFF, S_HISDIFF = 3, 1, 2, 3, 4, 5
LAYER, LEVEL = 100, 10000
LATE = 4102444800

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    v = int(v) & 0xffffffff
    if _get(ctx, sid) != v:
        ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v); ctx.dirty = True

def _times():
    return sorted(gamedata.table('challenge/climbtower/climb_tower_time'), key=lambda r: r['ID'])

def half_month(t):
    lt = clock.local(t - 4 * 3600)
    return (lt.tm_year * 12 + lt.tm_mon - 1) * 2 + (1 if lt.tm_mday >= 16 else 0)

def half_month_window(h):
    y, m = divmod(h // 2, 12)
    a = clock.parse(f'{y:04d}{m + 1:02d}{16 if h % 2 else 1:02d}0400')
    y2, m2 = divmod((h + 1) // 2, 12)
    return a, clock.parse(f'{y2:04d}{m2 + 1:02d}{16 if (h + 1) % 2 else 1:02d}0400')

def _cycle(ids, c):
    order = list(ids)
    random.Random(f'snowpeak-tower-{c}').shuffle(order)
    return order

def pick(h, ids):
    n = len(ids)
    c, i = divmod(h, n)
    order = _cycle(ids, c)
    if n > 1 and order[0] == _cycle(ids, c - 1)[-1]:
        order[0], order[1] = order[1], order[0]
    return order[i]

def period():
    now = clock.now()
    rows = _times()
    cur = next((r for r in rows if clock.parse(r.get('StartTime')) <= now < clock.parse(r.get('EndTime'))), None)
    if cur or not rows or now < max(clock.parse(r.get('EndTime')) for r in rows):
        return cur or (rows[-1] if rows else None)
    h = half_month(now)
    pid = pick(h, [r['ID'] for r in rows if r.get('Level1')])
    a, b = half_month_window(h)
    row = dict(next(r for r in rows if r['ID'] == pid))
    row['StartTime'], row['EndTime'] = clock.stamp(a), clock.stamp(b)
    return row

def _row(ctx):
    return next((r for r in _times() if r['ID'] == _get(ctx, S_TIME)), None) or period() or {}

def _reset(ctx):
    acc = ctx.account
    for k in [k for k in acc.p['Attrs'] if int(k) >> 16 == GID and (int(k) & 0xffff) != S_TIME]:
        acc.set_attr(GID, int(k) & 0xffff, 0); ctx.sync.attr(GID, int(k) & 0xffff, 0)
    ctx.dirty = True

@rpc('ClimbTowerLogic_CheckCycleLevel')
def check_cycle(ctx, a):
    r = period()
    if not r:
        return {}
    if _get(ctx, S_TIME) != r['ID']:
        _reset(ctx); _set(ctx, S_TIME, r['ID'])
    end = clock.parse(r.get('EndTime'))
    if end <= clock.now():
        end = LATE
    return {'timeID': r['ID'], 'cfg': {'nStartTime': clock.parse(r.get('StartTime')), 'nEndTime': end}}

def layers(ctx):
    r = _row(ctx)
    return [(1, i + 1, lv) for i, lv in enumerate(r.get('Level1') or [])] + [(2, i + 1, lv) for i, lv in enumerate(r.get('Level2') or [])]

def _order(tid):
    return next((r for r in gamedata.table('challenge/climbtower/climb_tower_levelorder') if r['ID'] == tid), {})

def _real_layer(ctx, kind, layer):
    n1 = len(_row(ctx).get('Level1') or [])
    return layer + n1 if kind == 2 and layer <= len(_row(ctx).get('Level2') or []) and layer <= n1 else layer

def _layer_levels(ctx, real):
    ls = layers(ctx)
    return ls[real - 1][2] if 0 < real <= len(ls) else []

def level_stars(ctx, tid):
    return bin(_get(ctx, LEVEL + tid) & 0x1ff).count('1')

def _cleared(ctx, real):
    lv = _layer_levels(ctx, real)
    return bool(lv) and all(ctx.account.get_attr(GID_PASS, int(_order(t).get('LevelID') or t)) > 0 for t in lv)

def _award_row(ctx, real):
    n1 = len(_row(ctx).get('Level1') or [])
    diff = max(1, _get(ctx, S_DIFF)) if real > n1 else 1
    rows = [r for r in gamedata.table('challenge/climbtower/climb_tower_award') if r['ID'] == real]
    return next((r for r in rows if int(r.get('Diff') or 1) == diff), rows[0] if rows else None)

def _claim(ctx, real, group):
    row, v = _award_row(ctx, real), _get(ctx, LAYER + real)
    if not row or v >> (group * 4) & 0xf:
        return []
    if group == 0:
        if not _cleared(ctx, real):
            return []
        items = row.get('FirstAward') or []
    else:
        stars = sum(level_stars(ctx, t) for t in _layer_levels(ctx, real))
        if stars < int(row.get(f'StarCount{group}') or 99):
            return []
        items = row.get(f'StarAward{group}') or []
    _set(ctx, LAYER + real, v | 1 << (group * 4))
    return [x[:5] for x in items if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4])]

@rpc('ClimbTowerLogic_GetReward')
def get_reward(ctx, a):
    a = a or {}
    real = _real_layer(ctx, int(a.get('nType') or 1), int(a.get('nLayer') or 0))
    groups = [int(a['nGroup'])] if a.get('nGroup') is not None else [0, 1, 2, 3]
    got = []
    for g in groups:
        got += _claim(ctx, real, g)
    return {'tbRewards': got}

@rpc('ClimbTowerLogic_OneClicReward')
def one_click(ctx, a):
    a = a or {}
    groups = [0] if int(a.get('nGroup') or 1) == 1 else [1, 2, 3]
    got = []
    for real in range(1, len(layers(ctx)) + 1):
        for g in groups:
            got += _claim(ctx, real, g)
    ctx.reply_api = 'ClimbTowerLogic_GetReward'
    return {'tbRewards': got}

@rpc('ClimbTowerLogic_SetLevelDiff')
def set_diff(ctx, a):
    d = int((a or {}).get('nDiff') or 0)
    _set(ctx, S_DIFF, d)
    if d > _get(ctx, S_HISDIFF):
        _set(ctx, S_HISDIFF, d)
    return {}

def _slot(ctx, tid):
    for kind, layer, ids in layers(ctx):
        if tid in ids:
            return S_PROG1 if kind == 1 else S_PROG2
    return S_PROG1

@rpc('ClimbTowerLogic_RecordProgres')
def record(ctx, a):
    a = a or {}
    tid, area, star = int(a.get('nID') or 0), int(a.get('nArea') or 1), int(a.get('nStar') or 0) & 7
    if tid:
        _set(ctx, LEVEL + tid, _get(ctx, LEVEL + tid) | star << ((max(1, area) - 1) * 3))
        _set(ctx, _slot(ctx, tid), tid | area << 24)
        base = 10 if _slot(ctx, tid) == S_PROG1 else 40
        for i, hp in enumerate(a.get('tbRoleHP') or []):
            if isinstance(hp, list) and len(hp) >= 2 and i < 3:
                _set(ctx, base + i * 10, int(hp[0])); _set(ctx, base + i * 10 + 1, int(hp[1]))
        if a.get('nTeamEnergy') is not None:
            _set(ctx, base + 2, int(a['nTeamEnergy']))
    return {}

@rpc('ClimbTowerLogic_RecordChallenged')
def challenged(ctx, a):
    tid = int((a or {}).get('nID') or 0)
    if tid:
        _set(ctx, LEVEL + tid, _get(ctx, LEVEL + tid) | 1 << 12)
    return {}

def _clear_slot(ctx, slot):
    _set(ctx, slot, 0)
    base = 10 if slot == S_PROG1 else 40
    for i in range(3):
        _set(ctx, base + i * 10, 0); _set(ctx, base + i * 10 + 1, 0)
    _set(ctx, base + 2, 0)

@rpc('ClimbTowerLogic_TowerGiveUp')
def give_up(ctx, a):
    _clear_slot(ctx, S_PROG1 if int((a or {}).get('nType') or 1) == 1 else S_PROG2)
    return {}

def on_clear(ctx, a):
    tid = int(a.get('nTowerID') or 0)
    if not tid:
        return
    slot = _slot(ctx, tid)
    area = max(1, _get(ctx, slot) >> 24) if _get(ctx, slot) & 0xffffff == tid else 3
    _set(ctx, LEVEL + tid, _get(ctx, LEVEL + tid) | (int(a.get('nStar') or 0) & 7) << ((min(area, 3) - 1) * 3) | 1 << 12)
    _clear_slot(ctx, slot)

def on_fail(ctx, a):
    tid = int(a.get('nTowerID') or 0)
    if tid and a.get('bClear'):
        _clear_slot(ctx, _slot(ctx, tid))
