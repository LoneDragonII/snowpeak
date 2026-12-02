"""RMOL (event 32 board battler): client _Mod/RMOL/DLC_RMOL.lua. Attribute group 172: 1 exp from fights today,
2 PvP wins, per session (_Mod/RMOL/config/main) session * 100 = grow exp (item 4,1,30,1 = rmolexp), session * 100 +
level = grow reward taken; group 173 per level: bit 31 cleared, bits 1-3 stars. Story levels pay Rewards_Win on the
first win, challenge levels on every win, Rewards_Lose on a loss. Tasks / WeeklyTasks are activity quests."""
import random
from . import gamedata, rewards
from .handlers import rpc

GID, LEVEL_GID, S_TODAY = 172, 173, 1
RANGE = 100

def _get(ctx, gid, sid):
    return ctx.account.get_attr(gid, sid)

def _set(ctx, gid, sid, v):
    v = int(v) & 0xffffffff
    if _get(ctx, gid, sid) != v:
        ctx.account.set_attr(gid, sid, v); ctx.sync.attr(gid, sid, v); ctx.dirty = True

def sessions():
    return gamedata.table('_Mod/RMOL/config/main')

def session_of(level):
    for s in sessions():
        for k in ('NormalLevels', 'ChallengeLevels', 'PvpLevels'):
            if level in (s.get(k) or []):
                return s, k
    return None, None

def quest_ids():
    from .features import open_row
    s = open_row('_Mod/RMOL/config/main', 'StartTime', 'EndTime') or {}
    return {int(i) for i in (s.get('Tasks') or []) + (s.get('WeeklyTasks') or [])}

def add_exp(ctx, n, session=None):
    from .features import open_row
    s = session or open_row('_Mod/RMOL/config/main', 'StartTime', 'EndTime') or (sessions()[-1] if sessions() else None)
    if s:
        sid = int(s['ID']) * RANGE
        _set(ctx, GID, sid, _get(ctx, GID, sid) + n)

@rpc('DLC_RMOL_EnterLevel')
def enter(ctx, a):
    a = a or {}
    ctx.session['rmol'] = random.randint(1, 99999)
    return {'Session': a.get('Session'), 'Level': a.get('Level')}

@rpc('DLC_RMOL_LevelGiveup')
def give_up(ctx, a):
    ctx.session.pop('rmol', None)
    return {'Level': (a or {}).get('Level')}

@rpc('DLC_RMOL_LevelEnd')
def level_end(ctx, a):
    a = a or {}
    ctx.session.pop('rmol', None)
    lid = int(a.get('Level') or 0)
    lv = next((r for r in gamedata.table('_Mod/RMOL/def/04_levels') if r.get('Id') == lid), None)
    s, kind = session_of(lid)
    if not lv:
        return {'Level': lid, 'Awards': [], 'ExpGain': 0}
    rec = _get(ctx, LEVEL_GID, lid)
    first = not rec >> 31 & 1
    win = bool(a.get('IsVictory'))
    if win:
        stars = 0
        for i, on in enumerate((a.get('Stars') or [])[:3], 1):
            if on:
                stars |= 1 << i
        _set(ctx, LEVEL_GID, lid, rec | stars | 1 << 31)
    items = lv.get('Rewards_Win') if win and (kind != 'NormalLevels' or first) else (lv.get('Rewards_Lose') if not win else [])
    got, exp = [], 0
    for x in items or []:
        if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4]):
            got.append(x[:5])
            if tuple(x[:4]) == (4, 1, 30, 1):
                exp += int(x[4])
    _set(ctx, GID, S_TODAY, _get(ctx, GID, S_TODAY) + exp)
    if win:
        from . import quests
        quests.event(ctx, 14)
    return {'Level': lid, 'Awards': got, 'ExpGain': exp}

def grow_level(ctx, s):
    exp = _get(ctx, GID, int(s['ID']) * RANGE)
    lvl = 1
    for r in sorted((r for r in gamedata.table('_Mod/RMOL/config/grow') if r.get('SessionID') == s['ID']), key=lambda r: r['Level']):
        lvl = r['Level']
        if exp < int(r.get('NextLevelEXP') or 0):
            break
        exp -= int(r.get('NextLevelEXP') or 0)
    return lvl

@rpc('DLC_RMOL_Get_Grow_Level_Awards')
def grow_awards(ctx, a):
    a = a or {}
    s = next((x for x in sessions() if x.get('ID') == int(a.get('Session') or 0)), None)
    if not s:
        return {'Levels': [], 'Awards': []}
    top, done, got = grow_level(ctx, s), [], []
    rows = {r['Level']: r for r in gamedata.table('_Mod/RMOL/config/grow') if r.get('SessionID') == s['ID']}
    for lv in a.get('Levels') or []:
        lv = int(lv)
        r = rows.get(lv)
        sid = int(s['ID']) * RANGE + lv
        if r and r.get('Award') and lv <= top and not _get(ctx, GID, sid):
            _set(ctx, GID, sid, 1)
            x = r['Award']
            if rewards.grant(ctx, x[:4], x[4]):
                got.append(x[:5])
            done.append(lv)
    return {'Levels': done, 'Awards': got}

@rpc('DLC_RMOL_Get_Task_Awards')
def task_awards(ctx, a):
    from . import quests
    a = a or {}
    q, ids, got, done = {r['ID']: r for r in gamedata.table('achievement/activity_quest') if 'ID' in r}, quest_ids(), [], []
    tasks = a.get('Tasks') or []
    for i in (tasks.values() if isinstance(tasks, dict) else tasks):
        if int(i) in q and int(i) in ids:
            g = quests._claim(ctx, quests.G_QUEST, int(i), q[int(i)])
            if g is not None:
                got += g; done.append(int(i))
    return {'Tasks': done, 'Awards': got}
