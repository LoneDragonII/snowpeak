"""Fishing (in the VirCapture world map): client Fishing/Fishing.lua, UMG/Fight/Widgets/Fish/*.
Attribute group 32: 1 fishing exp, 3 season (dlc/fishing/activities), 5 exp today, 10-19 level rewards taken
(bit level % 30 of 10 + level // 30), 20-29 collection rewards taken (same packing by reward id); per spot
10000 + spot * 10 + 1 catches; per fish 20000 + fish * 10 + 1 caught, +2 longest, +3 heaviest, +4/+5 new weight/length
record not yet seen, +6 best score; per dish 30000 + dish * 10 + 1 effect end time.
The server picks the fish when the line goes in (fishingnode FishWeight) and rolls its size by fishing level
(fish Length/Weight brackets) when it is landed. Exp per fish: 10 per quality step (the original value is not in the
client tables).
"""
import random, time
from . import gamedata, rewards
from .handlers import rpc

GID, S_EXP, S_ACT, S_TODAY = 32, 1, 3, 5
NODE, FISH, FOOD = 10000, 20000, 30000
EXP_ITEM = (4, 1, 9, 3)

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    v = int(v) & 0xffffffff
    if _get(ctx, sid) != v:
        ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v); ctx.dirty = True

def level(ctx):
    exp, lvl = _get(ctx, S_EXP), 1
    for r in sorted(gamedata.table('dlc/fishing/fishinglevel'), key=lambda r: r.get('Level') or 0):
        need = int(r.get('UpperExp') or 0)
        if need <= 0 or exp < need:
            break
        exp -= need; lvl = int(r['Level']) + 1
    return min(lvl, max((int(r.get('Level') or 1) for r in gamedata.table('dlc/fishing/fishinglevel')), default=1))

def add_exp(ctx, n):
    _set(ctx, S_EXP, _get(ctx, S_EXP) + n); _set(ctx, S_TODAY, _get(ctx, S_TODAY) + n)

def on_login(ctx):
    from . import clock
    now = clock.now()
    act = max((int(r['ID']) for r in gamedata.table('dlc/fishing/activities')
               if (clock.parse(r.get('StartTime')) or 0) <= now < (clock.parse(r.get('EndTime')) or 2 ** 40)), default=0)
    if act:
        _set(ctx, S_ACT, act)

def _bracket(rows, lvl):
    best = None
    for r in rows or []:
        if isinstance(r, list) and len(r) >= 3 and r[0] <= lvl:
            best = r
    return best

@rpc('FishingServer_BeginFishing')
def begin(ctx, a):
    a = a or {}
    node = next((r for r in gamedata.table('dlc/fishing/fishingnode') if r.get('ID') == int(a.get('nNodeID') or 0)), None)
    if not node:
        return {'sError': 'ui.TxtNotOpen'}
    pool = [(int(f[0]), int(f[1])) for f in node.get('FishWeight') or [] if isinstance(f, list) and len(f) >= 2 and int(f[1]) > 0]
    if not pool:
        return {'sError': 'ui.TxtNotOpen'}
    fid = random.choices([p[0] for p in pool], weights=[p[1] for p in pool])[0]
    ctx.session['fish'] = (int(node['ID']), fid)
    return {'nfishid': fid}

@rpc('FishingServer_EndFishing')
def end(ctx, a):
    caught = ctx.session.pop('fish', None)
    if not caught or int((a or {}).get('nState') or 0) != 1:
        return {}
    node, fid = caught
    fish = next((r for r in gamedata.table('dlc/fishing/fish') if r.get('ID') == fid), None)
    if not fish:
        return {}
    lvl = level(ctx)
    lb, wb = _bracket(fish.get('Length'), lvl) or [0, 10, 10], _bracket(fish.get('Weight'), lvl) or [0, 100, 100]
    length, weight = random.randint(int(lb[1]), int(lb[2])), random.randint(int(wb[1]), int(wb[2]))
    base = FISH + fid * 10
    _set(ctx, base + 1, _get(ctx, base + 1) + 1)
    if length > _get(ctx, base + 2):
        _set(ctx, base + 2, length); _set(ctx, base + 5, 1)
    if weight > _get(ctx, base + 3):
        _set(ctx, base + 3, weight); _set(ctx, base + 4, 1)
    _set(ctx, NODE + node * 10 + 1, _get(ctx, NODE + node * 10 + 1) + 1)
    exp = 10 * max(1, int(fish.get('Quality') or 1))
    add_exp(ctx, exp)
    drops = []
    for need_lvl, items in fish.get('ConvertFishMeat') or []:
        if need_lvl <= lvl:
            for x in items:
                if len(x) >= 5 and rewards.grant(ctx, x[:4], x[4]):
                    drops.append(x[:5])
            break
    return {'tbFishInfo': {'nID': fid, 'nLength': length, 'nWeight': weight, 'nCaughtNum': _get(ctx, base + 1),
                           'AddExp': list(EXP_ITEM) + [exp], 'tbDrops': drops}}

@rpc('FishingServer_ReadFishRecord')
def read_record(ctx, a):
    fid = int((a or {}).get('nFishID') or 0)
    _set(ctx, FISH + fid * 10 + 4, 0); _set(ctx, FISH + fid * 10 + 5, 0)
    return {}

def _flag(ctx, begin, i):
    return _get(ctx, begin + i // 30) >> (i % 30) & 1

def _set_flag(ctx, begin, i):
    _set(ctx, begin + i // 30, _get(ctx, begin + i // 30) | 1 << (i % 30))

def _grant_all(ctx, rw):
    return [x[:5] for x in rw or [] if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4])]

@rpc('FishingServer_GetLevelAward')
def level_award(ctx, a):
    lv = int((a or {}).get('nLevel') or 0)
    row = next((r for r in gamedata.table('dlc/fishing/fishinglevel') if r.get('Level') == lv), None)
    if not row or lv > level(ctx) or _flag(ctx, 10, lv):
        return {'sError': 'tip.star_not_enough'}
    _set_flag(ctx, 10, lv)
    return {'nLevel': lv, 'tbAward': _grant_all(ctx, row.get('Award'))}

def points(ctx):
    return sum(min(_get(ctx, FISH + int(f['ID']) * 10 + 1), int(f.get('rikiMaxStar') or 0)) for f in gamedata.table('dlc/fishing/fish'))

@rpc('FishingServer_GetCollectAward')
def collect_award(ctx, a):
    have, got, ids = points(ctx), [], []
    rows = {int(r['Id']): r for r in gamedata.table('dlc/fishing/rikiawardlist') if r.get('Id')}
    for i in (a or {}).get('tbIdList') or []:
        r = rows.get(int(i))
        if r and not _flag(ctx, 20, int(i)) and have >= int(r.get('Point') or 0):
            _set_flag(ctx, 20, int(i)); got += _grant_all(ctx, r.get('Rewards')); ids.append(int(i))
    return {'tbIdList': ids, 'tbAward': got}

@rpc('FishingServer_ConvertFood')
def convert_food(ctx, a):
    """Cooking: pay NeedItem per dish, get CreateItems; a buff dish runs for EffectTime minutes."""
    a = a or {}
    fid, n = int(a.get('nFoodID') or 0), max(1, int(a.get('nNum') or 1))
    food = next((r for r in gamedata.table('dlc/fishing/food') if r.get('ID') == fid), None)
    if not food:
        return {'sError': 'error.BadParam'}
    need = [x for x in food.get('NeedItem') or [] if isinstance(x, list) and len(x) >= 5]
    for x in need:
        it = ctx.account.find_stack(*x[:4])
        if not it or int(it.get('Count', 0)) < x[4] * n:
            return {'sError': 'tip.NotEnoughItem'}
    for x in need:
        rewards.take(ctx, x[:4], x[4] * n)
    got = []
    for x in food.get('CreateItems') or []:
        if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4] * n):
            got.append(x[:4] + [x[4] * n])
    if int(food.get('EffectTime') or 0) > 0 and int(food.get('FoodType') or 0) != 2:
        _set(ctx, FOOD + fid * 10 + 1, int(time.time()) + int(food['EffectTime']) * 60)
    return {'nFoodID': fid, 'nNum': n, 'tbAward': got}
