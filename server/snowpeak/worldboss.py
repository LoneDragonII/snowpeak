"""World Boss (event 34): client Challenge/WorldBoss/WorldBoss.lua. Attribute group 179: 0 boss id, 1 period
(challenge/worldboss/worldbosslist ActID), 2 attempts left, 3 day of the last refill; per period
1000 * (period - 1) + 10 * run: +1 recorded, +2 damage, +3..5 team (detail * 100 + particular).
Offline the "whole server" boss damage is the player's own (in millions, like the shared counter).
Tasks: TaskID (type 380 shared boss progress %, Param period) and TaskID2 (381 damage, 382 runs) activity quests."""
import random
from . import clock, gamedata
from .handlers import rpc
from .features import open_row

GID, ACT_SUB, RUN_SUB = 179, 1000, 10
ATTEMPTS = 3

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    v = int(v) & 0xffffffff
    if _get(ctx, sid) != v:
        ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v); ctx.dirty = True

def period():
    return open_row('challenge/worldboss/worldbosslist', 'StartTime', 'EndTime')

def quest_ids():
    r = period() or {}
    return {int(i) for i in (r.get('TaskID') or []) + (r.get('TaskID2') or [])}

def _today():
    from . import quests
    return quests.period_keys()[0] & 0xffffffff

def _refill(ctx):
    if _get(ctx, 3) != _today():
        _set(ctx, 3, _today()); _set(ctx, 2, ATTEMPTS)

@rpc('WorldBossLogic_CheckOpen')
def check_open(ctx, a):
    r = period()
    if not r:
        return {'nOpen': 0}
    _set(ctx, 0, int(r['Id'])); _set(ctx, 1, int(r['ActID']))
    _refill(ctx)
    return {'nOpen': 1}

def runs(ctx, act):
    out = []
    for i in range(1, 100):
        base = ACT_SUB * (act - 1) + RUN_SUB * i
        if not _get(ctx, base + 1):
            return out, base
        out.append(_get(ctx, base + 2))
    return out, None

def global_damage(ctx, act):
    return sum(runs(ctx, act)[0]) // 1000000

@rpc('WorldBossLogic_EnterLevel')
def enter(ctx, a):
    a = a or {}
    _refill(ctx)
    seed = random.randint(1, 99999)
    ctx.session['worldboss'] = seed
    act = int(a.get('nActID') or _get(ctx, 1))
    return {'nSeed': seed, 'levelId': int(a.get('nLevelID') or 0), 'num': global_damage(ctx, act)}

def _record(ctx, a):
    act = int(a.get('nActID') or _get(ctx, 1))
    dmg = max(0, min(int(a.get('nDamageNum') or 0), 0xffffffff))
    _, base = runs(ctx, act)
    if not act or base is None:
        return
    _set(ctx, base + 1, 1); _set(ctx, base + 2, dmg)
    _set(ctx, 2, max(0, _get(ctx, 2) - 1))
    _progress(ctx, act)

def _progress(ctx, act):
    from . import quests
    row = next((r for r in gamedata.table('challenge/worldboss/worldbosslist') if r.get('ActID') == act), {})
    levels = gamedata.table('challenge/worldboss/worldbosslevel')
    hp = int((levels[0] if levels else {}).get('BossMaxHp') or 1)
    dmg, _ = runs(ctx, act)
    q = {r['ID']: r for r in gamedata.table('achievement/activity_quest') if 'ID' in r}
    for tid in (row.get('TaskID') or []) + (row.get('TaskID2') or []):
        t = q.get(int(tid))
        if not t:
            continue
        value = {380: min(100, global_damage(ctx, act) * 100 // max(1, hp)), 381: sum(dmg), 382: len(dmg)}.get(t.get('Type'))
        if value is None:
            continue
        p, c = quests.get(ctx.account, quests.G_QUEST, int(tid))
        if not c and value > p:
            quests._put(ctx, quests.G_QUEST, int(tid), min(value, 2 ** 30), False)

@rpc('WorldBossLogic_LevelSettlement')
def settlement(ctx, a):
    ctx.session.pop('worldboss', None)
    _record(ctx, a or {})
    from . import quests
    quests.event(ctx, 14)
    return {}

@rpc('WorldBossLogic_LevelFail')
def fail(ctx, a):
    a = a or {}
    ctx.session.pop('worldboss', None)
    if not a.get('nManualExit'):
        _record(ctx, a)
    return {}

@rpc('WorldBossLogic_Record')
def record(ctx, a):
    return {'bRecord': bool((a or {}).get('bRecord'))}

@rpc('WorldBossLogic_UpdateProgressTask')
def update_tasks(ctx, a):
    _progress(ctx, _get(ctx, 1))
    return {}

@rpc('WorldBossLogic_GetReward')
def get_reward(ctx, a):
    from . import quests
    q, ids, got = {r['ID']: r for r in gamedata.table('achievement/activity_quest') if 'ID' in r}, quest_ids(), []
    for i in (a or {}).get('tbTaskID') or []:
        if int(i) in q and int(i) in ids:
            got += quests._claim(ctx, quests.G_QUEST, int(i), q[int(i)]) or []
    return {'tbAward': got}

@rpc('WorldBossLogic_CheckReward')
def check_reward(ctx, a):
    return {}
