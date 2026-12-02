"""Defense (tower defense, in most events): client Challenge/Defend/Defend.lua, attribute group 10.

sid 0 open act (challenge/defend/defend_act), 1 max/current difficulty (bits 0-15 / 16-31), 2 best wave, 3/4 wave
rewards claimed (bit per target index, 1-30 / 31-60), 5 adventure score (sum of run scores), 6 adventure level,
7 best single-run score, 8 current difficulty, 11 run counter, 20-30 score rewards claimed (bit index % 30 of word
20 + index // 30), 40+diff clears per difficulty. String attribute 10/1 = the saved run (waves survive a break).
The act changes with the event; a new act starts with fresh progress. Acts before event 8 have one level and no
difficulty choice (client nLevelID): the current difficulty is set to that level's so the client skips the empty
difficulty screen.
Event missions counted at a run's end: Defense points in total (type 206), the best kill streak (207, nMaxMultiKill)
and the best wave (73).
"""
import json, random
from . import clock, gamedata, rewards
from .handlers import rpc, HANDLERS
from .features import open_row

GID = 10
S_ACT, S_DIFF, S_WAVE, S_GOT1, S_GOT2, S_SCORE, S_LEVEL, S_BEST, S_CURDIFF, S_ROUND = 0, 1, 2, 3, 4, 5, 6, 7, 8, 11
S_LVAWARD, S_PASS = 20, 40
STR_FIGHT = 1
T_POINTS, T_STREAK, T_WAVE = 206, 207, 73

def _set(ctx, sid, v):
    ctx.account.set_attr(GID, sid, int(v)); ctx.sync.attr(GID, sid, int(v)); ctx.dirty = True

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def ensure_act(ctx):
    """The open defense act; switching act resets its progress. Returns the act row or None."""
    row = open_row('challenge/defend/defend_act', 'StartTime', 'EndTime')
    if not row:
        return None
    if _get(ctx, S_ACT) != row['ID']:
        _set(ctx, S_ACT, row['ID'])
        for sid in [S_WAVE, S_GOT1, S_GOT2, S_SCORE, S_LEVEL, S_BEST] + list(range(S_LVAWARD, S_LVAWARD + 11)):
            if _get(ctx, sid):
                _set(ctx, sid, 0)
        ctx.account.set_str_attr(GID, STR_FIGHT, ''); ctx.sync.str_attr(GID, STR_FIGHT, '')
    ids = row.get('LevelId')
    if not isinstance(ids, list) and ids:
        lv = gamedata.by_id('challenge/Defend/level', 'LevelId').get(ids) or {}
        d = int(lv.get('Diff') or 1)
        if _get(ctx, S_CURDIFF) != d:
            _set(ctx, S_CURDIFF, d)
            _set(ctx, S_DIFF, max(_get(ctx, S_DIFF) & 0xffff, d) | d << 16)
    return row

def _level(ctx, row=None):
    """The level row of the open act at the current difficulty."""
    row = row or ensure_act(ctx)
    if not row:
        return None
    diff = _get(ctx, S_CURDIFF)
    ids = row.get('LevelId')
    ids = ids if isinstance(ids, list) else [ids]
    levels = gamedata.by_id('challenge/Defend/level', 'LevelId')
    for lid in ids:
        lv = levels.get(lid)
        if lv and (len(ids) == 1 or int(lv.get('Diff') or 0) == diff):
            return lv
    return None

@rpc('DefendLogic_CheckOpenAct')
def check_open(ctx, a):
    row = ensure_act(ctx)
    if not row:
        return {'bOpen': False}
    return {'bOpen': True, 'nId': row['ID'], 'nBeginTime': clock.parse(row.get('StartTime')),
            'nEndTime': clock.parse(row.get('EndTime'))}

@rpc('DefendLogic_SelectDiff')
def select_diff(ctx, a):
    d = int((a or {}).get('nDiffId') or 0)
    if d <= 0:
        return {'sErr': 'error.BadParam'}
    ensure_act(ctx)
    _set(ctx, S_CURDIFF, d)
    v = _get(ctx, S_DIFF)
    _set(ctx, S_DIFF, max(v & 0xffff, d) | d << 16)
    return {}

@rpc('DefendLogic_EnterLevel')
def enter_level(ctx, a):
    ensure_act(ctx)
    seed = random.randint(1, 99999)
    ctx.session['defend'] = {'id': (a or {}).get('nID'), 'seed': seed}
    if not ctx.account.get_str_attr(GID, STR_FIGHT):
        _set(ctx, S_ROUND, _get(ctx, S_ROUND) + 1)
    return {'nSeed': seed}

@rpc('DefendLogic_SaveFightData')
def save_fight(ctx, a):
    s = json.dumps((a or {}).get('tbData') or {}, separators=(',', ':'))
    ctx.account.set_str_attr(GID, STR_FIGHT, s); ctx.sync.str_attr(GID, STR_FIGHT, s); ctx.dirty = True
    return {}

@rpc('DefendLogic_ClearFightData')
def clear_fight(ctx, a):
    ctx.account.set_str_attr(GID, STR_FIGHT, ''); ctx.sync.str_attr(GID, STR_FIGHT, ''); ctx.dirty = True
    a = a or {}
    return {'nScore': int(a.get('nScore') or 0), 'nWave': int(a.get('nWave') or 0)}

@rpc('DefendLogic_LevelSettlement')
def settlement(ctx, a):
    """A run ended: best wave, adventure score, best score, clears; the saved run is cleared."""
    a = a or {}
    ensure_act(ctx)
    wave, score = int(a.get('nWave') or 0), max(0, int(a.get('nScore') or 0))
    if wave > _get(ctx, S_WAVE):
        _set(ctx, S_WAVE, wave)
    if score:
        _set(ctx, S_SCORE, _get(ctx, S_SCORE) + score)
        if score > _get(ctx, S_BEST):
            _set(ctx, S_BEST, score)
    if a.get('bSuccess'):
        d = int(a.get('nDiff') or _get(ctx, S_CURDIFF) or 0)
        _set(ctx, S_PASS + d, _get(ctx, S_PASS + d) + 1)
    ctx.account.set_str_attr(GID, STR_FIGHT, ''); ctx.sync.str_attr(GID, STR_FIGHT, '')
    ctx.session.pop('defend', None)
    from . import quests
    quests.event(ctx, 14)
    if score:
        quests.event(ctx, T_POINTS, score)
    quests.state(ctx, T_STREAK, int(a.get('nMaxMultiKill') or 0))
    quests.state(ctx, T_WAVE, wave)
    return {}

def _awards(v):
    return [v] if v and not isinstance(v[0], list) else (v or [])

@rpc('DefendLogic_GetReward')
def get_reward(ctx, a):
    """Wave targets of the level (challenge/defend/level_target, Type 1 = reach wave Param): one, or all reached."""
    a = a or {}
    lv = _level(ctx)
    if not lv:
        return {'tbReward': []}
    targets = gamedata.by_id('challenge/defend/level_target', 'Id')
    idxs = range(1, len(lv.get('Target') or []) + 1) if a.get('bAll') else [int(a.get('nIdx') or 0)]
    got = []
    for idx in idxs:
        if not 1 <= idx <= len(lv.get('Target') or []):
            continue
        t = targets.get(lv['Target'][idx - 1])
        sid, bit = (S_GOT1, idx) if idx <= 30 else (S_GOT2, idx - 30)
        if not t or int(t.get('Type') or 0) != 1 or _get(ctx, S_WAVE) < int(t.get('Param') or 0) or _get(ctx, sid) >> bit & 1:
            continue
        for x in _awards(t.get('Award')):
            if rewards.grant(ctx, x[:4], x[4]):
                got.append(x[:5])
        _set(ctx, sid, _get(ctx, sid) | 1 << bit)
    return {'tbReward': got, 'bGetAll': bool(a.get('bAll'))}

@rpc('DefendLogic_GetLevelAward')
def get_level_award(ctx, a):
    """Adventure score rewards (challenge/defend/levelaward_list of the act): every listed index reached."""
    act = ensure_act(ctx)
    if not act:
        return {'sErr': 'ui.TxtNotOpen'}
    rows = {int(r['Index']): r for r in gamedata.table('challenge/defend/levelaward_list') if r.get('ActID') == act['ID']}
    got = []
    for idx in (a or {}).get('tbIdList') or []:
        r = rows.get(int(idx))
        sid, bit = S_LVAWARD + int(idx) // 30, int(idx) % 30
        if not r or _get(ctx, S_SCORE) < int(r.get('NeedExp') or 0) or _get(ctx, sid) >> bit & 1:
            continue
        for x in _awards(r.get('AwardList')):
            if rewards.grant(ctx, x[:4], x[4]):
                got.append(x[:5])
        _set(ctx, sid, _get(ctx, sid) | 1 << bit)
    return {'tbAwardList': got}
