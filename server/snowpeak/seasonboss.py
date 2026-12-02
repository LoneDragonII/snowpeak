"""Team Boss in events (Season Boss): client Challenge/SeasonBoss/SeasonBoss.lua.

Attribute group 18: sid 1 season (challenge/seasonboss/seasonlist ActID), 2 half (TermID 1/2), 3 highest tier
unlocked per zone (zone 1 * 100 + zone 2), 6/7 history best tier per zone. String attributes of group 26, per boss
level: 10*id + 100 + {1,2,3} team, +4 best score (damage), +5 time, +6 clears, +7 tries. Tasks are activity quests
(seasonlist TaskID, type 2 = clear level Param), claimed with SeasonBoss_GetReward. The event pak opens both halves;
the first one is used. A new season starts with fresh records.
"""
import random
from . import clock, gamedata, quests
from .handlers import rpc

GID, SGID, S_ACT, S_TERM, S_TIER = 18, 26, 1, 2, 3
BASE, SUB = 100, 10

def _open_rows():
    now = clock.now()
    return [r for r in gamedata.table('challenge/seasonboss/seasonlist')
            if clock.parse(r.get('StartTime')) <= now < clock.parse(r.get('EndTime') or '0')]

def current_rows(ctx):
    act, term = ctx.account.get_attr(GID, S_ACT), ctx.account.get_attr(GID, S_TERM)
    return [r for r in _open_rows() if r.get('ActID') == act and r.get('TermID') == term]

def task_ids():
    """Quest ids of the open season's tasks (for quests.active)."""
    return {t for r in _open_rows() for t in r.get('TaskID') or []}

def _sset(ctx, sid, v):
    ctx.account.set_str_attr(SGID, sid, str(v)); ctx.sync.str_attr(SGID, sid, str(v)); ctx.dirty = True

def _sget(ctx, sid):
    try:
        return int(float(ctx.account.get_str_attr(SGID, sid) or 0))
    except ValueError:
        return 0

def _set(ctx, sid, v):
    ctx.account.set_attr(GID, sid, int(v)); ctx.sync.attr(GID, sid, int(v)); ctx.dirty = True

def ensure(ctx):
    """Point the account at the open season (first half). Returns True when it changed."""
    rows = _open_rows()
    if not rows:
        return False
    act = max(r['ActID'] for r in rows)
    term = min(r['TermID'] for r in rows if r['ActID'] == act)
    if ctx.account.get_attr(GID, S_ACT) == act and ctx.account.get_attr(GID, S_TERM) == term:
        return False
    if ctx.account.get_attr(GID, S_ACT) != act:
        for sid in [int(k) & 0xffff for k in ctx.account.p.get('StrAttrs', {}) if int(k) >> 16 == SGID]:
            if ctx.account.get_str_attr(SGID, sid):
                _sset(ctx, sid, '')
    _set(ctx, S_ACT, act); _set(ctx, S_TERM, term); _set(ctx, S_TIER, 101)
    return True

@rpc('SeasonBoss_CheckOpen')
def check_open(ctx, a):
    changed = ensure(ctx)
    return {'bForceEnter': bool((a or {}).get('ForceEnter')), 'bNeedReresh': changed}

@rpc('SeasonBoss_EnterLevel')
def enter_level(ctx, a):
    ensure(ctx)
    seed = random.randint(1, 99999)
    ctx.session['seasonboss'] = {'id': int((a or {}).get('nID') or 0), 'seed': seed}
    return {'nSeed': seed}

def _record(ctx, a, cleared):
    a = a or {}
    lid = int(a.get('nID') or 0)
    if not lid:
        return
    base, dmg = SUB * lid + BASE, max(0, int(a.get('nDamage') or 0))
    if dmg > _sget(ctx, base + 4):
        _sset(ctx, base + 4, dmg)
        if a.get('nTime'):
            _sset(ctx, base + 5, int(a['nTime']))
    _sset(ctx, base + 7, _sget(ctx, base + 7) + 1)
    if cleared:
        _sset(ctx, base + 6, _sget(ctx, base + 6) + 1)
        zone, tier = int(a.get('nZoneID') or 1), int(a.get('nDiff') or 1)
        v = ctx.account.get_attr(GID, S_TIER)
        z1, z2 = v // 100, v % 100
        if zone == 1 and tier + 1 > z1:
            z1 = tier + 1
        elif zone != 1 and tier + 1 > z2:
            z2 = tier + 1
        _set(ctx, S_TIER, z1 * 100 + z2)
        for r in current_rows(ctx):                     # the zone's task at the same position as the level
            lv, tasks = r.get('LevelList') or [], r.get('TaskID') or []
            if lid in lv and lv.index(lid) < len(tasks):
                tid = tasks[lv.index(lid)]
                p, c = quests.get(ctx.account, quests.G_QUEST, tid)
                if not c and p < 1:
                    quests._put(ctx, quests.G_QUEST, tid, 1, False)

@rpc('SeasonBoss_LevelSettlement')
def settlement(ctx, a):
    ensure(ctx)
    _record(ctx, a, True)
    ctx.session.pop('seasonboss', None)
    quests.event(ctx, 14)
    return {}

@rpc('SeasonBoss_LevelFail')
def level_fail(ctx, a):
    _record(ctx, a, False)
    ctx.session.pop('seasonboss', None)
    return {}

@rpc('SeasonBoss_Record')
def record(ctx, a):
    a = a or {}
    lid = int(a.get('nID') or 0)
    if lid and int(a.get('nDamage') or 0) > _sget(ctx, SUB * lid + BASE + 4):
        _sset(ctx, SUB * lid + BASE + 4, int(a['nDamage']))
    return {'bRecord': bool(a.get('bRecord'))}

@rpc('SeasonBoss_GetReward')
def get_reward(ctx, a):
    return {'tbAward': quests.claim_quests(ctx, (a or {}).get('tbTaskID') or [])}
