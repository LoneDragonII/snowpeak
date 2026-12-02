"""Girl Rush (side-scrolling shooter mode): client GirlRush/*.lua.
A level's clears are attribute 22/level (like stages). Attribute 158/level packs the loadout and best rating as bits
(client GirlRushConfig): role 0-13, weapon 14-17, skill 18-21, fire mode 22-25, best rating 26-30 (1 best .. 4).
Rewards (girlrush/girlrushaward: per season Index, Level, Condition {1, level, clears} / {2, level, rating}, Award)
are claimed once each (attribute 160/Index = 1); GirlRush_GetAward {nIndex = -1} claims every reachable one.
"""
import random
from . import gamedata, rewards
from .handlers import rpc, GID_PASS

GID, GID_AWARD = 158, 160
ROLE, WEAPON, SKILL, FIRE, RATING = (0, 13), (14, 17), (18, 21), (22, 25), (26, 30)

def _bits(v, f):
    return v >> f[0] & ((1 << (f[1] - f[0] + 1)) - 1)

def _put(v, f, x):
    m = ((1 << (f[1] - f[0] + 1)) - 1) << f[0]
    return (v & ~m | (int(x) << f[0]) & m) & 0xffffffff

def _store(ctx, lid, v):
    ctx.account.set_attr(GID, lid, v); ctx.sync.attr(GID, lid, v); ctx.dirty = True

@rpc('GirlRush_EnterLevel')
def enter(ctx, a):
    return {'nSeed': random.randint(1, 99999)}

@rpc('GirlRush_LevelSettlement')
def settlement(ctx, a):
    a = a or {}
    lid, rating = int(a.get('nID') or 0), int(a.get('nScoreLevel') or 4)
    if lid:
        acc = ctx.account
        acc.set_attr(GID_PASS, lid, acc.get_attr(GID_PASS, lid) + 1); ctx.sync.attr(GID_PASS, lid, acc.get_attr(GID_PASS, lid))
        v = acc.get_attr(GID, lid)
        if not _bits(v, RATING) or rating < _bits(v, RATING):
            _store(ctx, lid, _put(v, RATING, rating))
        ctx.dirty = True
        from . import quests
        quests.event(ctx, 14); quests.event(ctx, 2, 1, ('lvl', lid))
    return []

@rpc('GirlRush_LevelFail')
def fail(ctx, a):
    return {}

@rpc('GirlRush_SaveData')
def save(ctx, a):
    a = a or {}
    lid = int(a.get('nLeveId') or 0)
    if lid:
        v = ctx.account.get_attr(GID, lid)
        for f, k in ((ROLE, 'nRoleId'), (WEAPON, 'nWeaponIdx'), (SKILL, 'nSkillIdx'), (FIRE, 'nFireModel')):
            if a.get(k) is not None:
                v = _put(v, f, a[k])
        _store(ctx, lid, v)
    return {}

def _met(ctx, cond):
    for c in cond or []:
        if not isinstance(c, list) or len(c) < 2:
            continue
        lid = int(c[1])
        if c[0] == 1 and ctx.account.get_attr(GID_PASS, lid) < int(c[2] if len(c) > 2 else 1):
            return False
        if c[0] == 2 and not (ctx.account.get_attr(GID_PASS, lid) and 0 < _bits(ctx.account.get_attr(GID, lid), RATING) <= int(c[2] if len(c) > 2 else 1)):
            return False
    return True

@rpc('GirlRush_GetAward')
def get_award(ctx, a):
    idx = int((a or {}).get('nIndex') or -1)
    got = []
    for r in gamedata.table('girlrush/girlrushaward'):
        i = int(r.get('Index') or 0)
        if (idx != -1 and i != idx) or ctx.account.get_attr(GID_AWARD, i) == 1 or not _met(ctx, r.get('Condition')):
            continue
        for x in r.get('Award') or []:
            if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4]):
                got.append(x[:5])
        ctx.account.set_attr(GID_AWARD, i, 1); ctx.sync.attr(GID_AWARD, i, 1); ctx.dirty = True
    return {'tbAward': got}
