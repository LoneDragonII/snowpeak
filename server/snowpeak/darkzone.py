"""Open-world zones (Challenge/DarkZone/DarkZone.lua): the 2024 hunting grounds (dlc/darkzone/activity/darkzone rows 3-4)
and the DLC2/DLC3 worlds of events 2 and 4 (their periods only open through the event pak). Attribute group 16:
1 open period, 2 current level (level | period << 16), 3 entries, 5 entry time; string attributes of group 16:
1 + position of the level in the period's Levels = the client's saved exploration (killed patrols, used points, done
tasks, team state, position), stored as the client sends it. The hunting grounds drop nothing (their patrols and points
have no DropMoney), so there is nothing to exchange there.
Event 2's world (level 11, dlc/darkzone/activity/level_common): DarkZone_ExchangeData turns the run's data samples
(fight data nDataSimple, SimpleRate per lot, ExchangeRate [per sample, per full lot]) into its PointItem, up to
PointMax over the level's total (nTotalPoint); DarkZone_GetGainReward pays a gain.txt row once its Point is reached
(bit nId of nGainGot); DarkZone_ExchangeKey echoes the submitted key chips.
Exploration level (events 3-4, level_list by the open period): explore_exp_box items (rewards.py) add to sid 6 (exp),
levels in sid 7 (NeedExp = exp from the previous level); DarkZone_GetLevelAward {tbIdList} pays each reached level's
AwardList once (sids 8-11, bit level % 30 of 8 + level // 30)."""
import json, random
from . import clock, gamedata
from .handlers import rpc
from .features import open_row

GID, S_ACT, S_LEVEL, S_ROUND, S_TIME, STR_BASE = 16, 1, 2, 3, 5, 1
S_EXP, S_EXLEVEL, S_AWARD = 6, 7, 8

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    v = int(v) & 0xffffffff
    if _get(ctx, sid) != v:
        ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v); ctx.dirty = True

def period():
    return open_row('dlc/darkzone/activity/darkzone', 'BeginTime', 'EndTime')

def _data_id(ctx, level):
    act = _get(ctx, S_ACT)
    row = next((r for r in gamedata.table('dlc/darkzone/activity/darkzone') if r.get('ID') == act), {})
    levels = row.get('Levels') or []
    return STR_BASE + (levels.index(level) + 1 if level in levels else 0)

@rpc('DarkZone_CheckOpenAct')
def check_open(ctx, a):
    r = period()
    if not r:
        return {'bOpen': False}
    _set(ctx, S_ACT, int(r['ID']))
    return {'bOpen': True, 'nId': r['ID'], 'nBeginTime': clock.parse(r.get('BeginTime')), 'nEndTime': clock.parse(r.get('EndTime'))}

@rpc('DarkZone_EnterLevel')
def enter(ctx, a):
    level = int((a or {}).get('nLevelID') or 0)
    _set(ctx, S_LEVEL, level | _get(ctx, S_ACT) << 16)
    _set(ctx, S_ROUND, _get(ctx, S_ROUND) + 1)
    _set(ctx, S_TIME, int(clock.now()))
    seed = random.randint(1, 99999)
    ctx.session['darkzone'] = seed
    return {'nSeed': seed}

@rpc('DarkZone_EnterMiniLevel')
def enter_mini(ctx, a):
    return {'nSeed': random.randint(1, 99999)}

@rpc('DarkZone_SaveFightData')
def save(ctx, a):
    a = a or {}
    level = int(a.get('nLevelID') or (_get(ctx, S_LEVEL) & 0xffff))
    data = a.get('tbData')
    if data is not None:
        s = json.dumps(data, separators=(',', ':'), ensure_ascii=False)
        sid = _data_id(ctx, level)
        ctx.account.set_str_attr(GID, sid, s); ctx.sync.str_attr(GID, sid, s); ctx.dirty = True
    return {}

@rpc('DarkZone_LeaveLevel')
def leave(ctx, a):
    ctx.session.pop('darkzone', None)
    return {}

@rpc('DarkZone_EndExplore')
def end_explore(ctx, a):
    level = int((a or {}).get('nLevelID') or (_get(ctx, S_LEVEL) & 0xffff))
    sid = _data_id(ctx, level)
    ctx.account.set_str_attr(GID, sid, ''); ctx.sync.str_attr(GID, sid, ''); ctx.dirty = True
    return {'nLevelID': level}

def _common(level):
    return next((r for r in gamedata.table('dlc/darkzone/activity/level_common') if r.get('LevelID') == level), {})

def _fight(ctx, level):
    sid = _data_id(ctx, level)
    try:
        d = json.loads(ctx.account.get_str_attr(GID, sid) or '{}')
    except ValueError:
        d = {}
    return sid, d if isinstance(d, dict) else {}

def _put_fight(ctx, sid, d):
    s = json.dumps(d, separators=(',', ':'), ensure_ascii=False)
    ctx.account.set_str_attr(GID, sid, s); ctx.sync.str_attr(GID, sid, s); ctx.dirty = True

def _pay(ctx, items):
    from . import rewards
    return [x[:5] for x in items or [] if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4])]

@rpc('DarkZone_ExchangeData')
def exchange(ctx, a):
    level = int((a or {}).get('nLevelID') or (_get(ctx, S_LEVEL) & 0xffff))
    conf = _common(level)
    sid, d = _fight(ctx, level)
    samples, lot = int(d.get('nDataSimple') or 0), int(conf.get('SimpleRate') or 0)
    rate = list(conf.get('ExchangeRate') or []) + [0, 0]
    if not samples or not lot or not conf.get('PointItem'):
        return {'tbReward': []}
    pts = int(samples % lot * float(rate[0]) + samples // lot * float(rate[1]))
    total, cap = int(d.get('nTotalPoint') or 0), int(conf.get('PointMax') or 0)
    if cap:
        pts = max(0, min(pts, cap - total))
    d['nDataSimple'], d['nTotalPoint'], d['nCurTotalPoint'] = 0, total + pts, 0
    _put_fight(ctx, sid, d)
    return {'tbReward': _pay(ctx, [list(conf['PointItem'][:4]) + [pts]]) if pts else []}

@rpc('DarkZone_GetGainReward')
def gain_reward(ctx, a):
    a = a or {}
    level, gid = int(a.get('nLevelID') or 0), int(a.get('nGainId') or 0)
    row = next((r for r in gamedata.table('dlc/darkzone/activity/gain') if r.get('LevelID') == level and r.get('ID') == gid), None)
    sid, d = _fight(ctx, level)
    got = int(d.get('nGainGot') or 0)
    if not row or got >> gid & 1 or int(d.get('nTotalPoint') or 0) < int(row.get('Point') or 0):
        return {'tbReward': []}
    d['nGainGot'] = got | 1 << gid
    _put_fight(ctx, sid, d)
    return {'tbReward': _pay(ctx, row.get('Reward'))}

@rpc('DarkZone_ExchangeKey')
def exchange_key(ctx, a):
    return {'nNum': int((a or {}).get('nNum') or 0)}

def _levels(ctx):
    act = _get(ctx, S_ACT)
    return {int(r['Level']): r for r in gamedata.table('dlc/darkzone/activity/level_list') if r.get('ID') == act}

def add_exp(ctx, n):
    """Exploration exp (explore_exp_box): levels up through level_list of the open period."""
    levels = _levels(ctx)
    exp, lvl = _get(ctx, S_EXP) + int(n), _get(ctx, S_EXLEVEL)
    while lvl + 1 in levels and exp >= int(levels[lvl + 1].get('NeedExp') or 0):
        exp -= int(levels[lvl + 1].get('NeedExp') or 0); lvl += 1
    if lvl + 1 not in levels:
        exp = min(exp, int((levels.get(lvl) or {}).get('NeedExp') or exp))
    _set(ctx, S_EXP, exp); _set(ctx, S_EXLEVEL, lvl)

@rpc('DarkZone_GetLevelAward')
def level_award(ctx, a):
    levels, cur, lists = _levels(ctx), _get(ctx, S_EXLEVEL), []
    for lv in (a or {}).get('tbIdList') or []:
        lv = int(lv)
        row = levels.get(lv)
        sid, bit = S_AWARD + lv // 30, lv % 30
        if not row or lv > cur or not row.get('AwardList') or _get(ctx, sid) >> bit & 1:
            continue
        _set(ctx, sid, _get(ctx, sid) | 1 << bit)
        lists.append(_pay(ctx, row.get('AwardList')))
    return {'tbAwardList': lists, 'tbAward': [x for l in lists for x in l]}

@rpc('DarkZone_TrySpawnHunter')
def spawn_hunter(ctx, a):
    ctx.reply_api = False
    return None
