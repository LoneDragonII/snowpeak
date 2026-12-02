"""Rogue3D ("Paradox Maze", permanent with event seasons): client DLC/Rogue3D/*.lua. The client plays the run and
saves it (Rogue3D_SaveFightData -> string attribute 56/1, season 56/2). Attribute group 124 (Rogue3DLogic.lua):
1 period, 2 exp, 3 level, 4 run number, 5 difficulty, 6 gameplay, 7 talent, 8 entered, 9 runs today,
20 + difficulty clears, 40-50 level rewards taken (bit level % 30 of 40 + level // 30), 100+ tech levels,
500+ tech locks; season: 1001 season, 1004 run number, 1006 gameplay, 1007 talent, 1008 entered.
A finished run pays its reached room count in adventure exp (timelist ExpItem, x CoinMultiple) and tech points
(cash TechCoin, x TechnologyMultiple); the original amounts were server-side and are not in the client tables."""
import json, random
from . import gamedata, rewards
from .handlers import rpc
from .features import open_row

GID, STR_GID = 124, 56
S_ACT, S_EXP, S_LEVEL, S_RUN, S_DIFF, S_PLAY, S_TALENT, S_ENTER, S_DAILY = 1, 2, 3, 4, 5, 6, 7, 8, 9
PASS, AWARD, TECH, LOCK = 20, 40, 100, 500
SEASON, SEASON_RUN, SEASON_PLAY, SEASON_TALENT, SEASON_ENTER = 1001, 1004, 1006, 1007, 1008
STR_RUN, STR_SEASON_RUN = 1, 2
EXP_PER_ROOM, TECH_PER_ROOM = 50, 20

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    v = int(v) & 0xffffffff
    if _get(ctx, sid) != v:
        ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v); ctx.dirty = True

def _t(name):
    return gamedata.table(f'dlc/rogue3d/{name}')

def period():
    return open_row('dlc/rogue3d/server_04_timelist', 'StartTime', 'EndTime') or (_t('server_04_timelist') or [None])[-1]

def season():
    return open_row('dlc/rogue3d/server_10_season', 'OpenTime', 'CloseTime')

def quest_ids():
    out = set()
    for r in (period(), season()):
        for k in ('Daily', 'Weekly', 'Normal', 'ManualTask'):
            out |= {int(i) for i in (r or {}).get(k) or []}
    return out

def add_exp(ctx, n):
    exp, lvl = _get(ctx, S_EXP) + n, max(1, _get(ctx, S_LEVEL))
    rows = {r['Level']: r for r in _t('server_05_levelaward_list')}
    while lvl + 1 in rows and exp >= int(rows[lvl].get('NeedExp') or 0) > 0:
        exp -= int(rows[lvl]['NeedExp']); lvl += 1
    _set(ctx, S_LEVEL, lvl); _set(ctx, S_EXP, exp)

@rpc('Rogue3D_CheckOpenAct')
def check_open(ctx, a):
    p = period()
    if p:
        _set(ctx, S_ACT, int(p['ID']))
    if not _get(ctx, S_LEVEL):
        _set(ctx, S_LEVEL, 1)
    s = season()
    if s:
        _set(ctx, SEASON, int(s['SeasonID']))
    return {'bOpen': bool(p)}

def _diff(did):
    return next((r for r in _t('server_01_difficult') if r.get('DifficultID') == did), None)

@rpc('Rogue3D_SelectDiff')
def select_diff(ctx, a):
    d = _diff(int((a or {}).get('nDiffId') or 0))
    if not d or not d.get('GameplayGroup'):
        return {'sErr': 'rogue3.massage_gameProcessError'}
    _set(ctx, S_DIFF, d['DifficultID']); _set(ctx, S_PLAY, random.choice(d['GameplayGroup']))
    return {}

@rpc('Rogue3D_SelectMode')
def select_mode(ctx, a):
    return {}

@rpc('Rogue3D_SelectTalent')
def select_talent(ctx, a):
    _set(ctx, S_TALENT, int((a or {}).get('nTalentId') or 0))
    return {}

@rpc('Rogue3D_SelectSeasonTalent')
def select_season_talent(ctx, a):
    _set(ctx, SEASON_TALENT, int((a or {}).get('nTalentId') or 0))
    return {}

@rpc('Rogue3D_EnterLevel')
def enter(ctx, a):
    _set(ctx, S_ENTER, _get(ctx, S_ENTER) + 1)
    return {'nSeed': random.randint(1, 10 ** 9)}

@rpc('Rogue3D_EnterSeasonLevel')
def enter_season(ctx, a):
    d = _diff(int((a or {}).get('nDiffId') or 0))
    if d and d.get('GameplayGroup'):
        _set(ctx, SEASON_PLAY, random.choice(d['GameplayGroup']))
    _set(ctx, SEASON_ENTER, 1)
    return {'nSeed': random.randint(1, 10 ** 9)}

def _store(ctx, sid, data):
    s = data if isinstance(data, str) else json.dumps(data, separators=(',', ':'), ensure_ascii=False)
    ctx.account.set_str_attr(STR_GID, sid, s); ctx.sync.str_attr(STR_GID, sid, s); ctx.dirty = True

@rpc('Rogue3D_SaveFightData')
def save(ctx, a):
    _store(ctx, STR_RUN, (a or {}).get('tbData') or {})
    return {}

@rpc('Rogue3D_SaveSeasonFightData')
def save_season(ctx, a):
    _store(ctx, STR_SEASON_RUN, (a or {}).get('tbData') or {})
    return {}

@rpc('Rogue3D_RoomSettlement')
def room(ctx, a):
    return {}

@rpc('Rogue3D_SeasonRoomSettlement')
def season_room(ctx, a):
    return {}

def _rooms(data):
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            data = {}
    return int((data or {}).get('nodeId') or 0) if isinstance(data, dict) else 0

def _finish(ctx, a, str_sid, enter_sid, run_sid, diff):
    a = a or {}
    rooms = _rooms(a.get('tbFightData')) or _rooms(ctx.account.get_str_attr(STR_GID, str_sid))
    d = _diff(int(a.get('nDiffId') or diff)) or {}
    p = period() or {}
    award = []
    if rooms:
        exp = rooms * EXP_PER_ROOM * int(d.get('CoinMultiple') or 10000) // 10000
        tech = rooms * TECH_PER_ROOM * int(d.get('TechnologyMultiple') or 10000) // 10000
        item = p.get('ExpItem') or [4, 1, 18, 1]
        if exp and rewards.grant(ctx, item, exp):
            award.append(list(item[:4]) + [exp])
        cash = int(p.get('TechCoin') or 25)
        if tech:
            v = ctx.account.get_attr(rewards.CURRENCY_GROUP, cash * 2 + 1) + tech
            ctx.account.set_attr(rewards.CURRENCY_GROUP, cash * 2 + 1, v); ctx.sync.attr(rewards.CURRENCY_GROUP, cash * 2 + 1, v)
            award.append([cash, tech])
    if a.get('tbFightData') is not None and str_sid == STR_SEASON_RUN:
        from . import rogue3d_journey
        award += rogue3d_journey.key_drops(ctx, a.get('tbMember'))
        from . import rogue3d_lottery
        award += rogue3d_lottery.season_drops(ctx, rooms)
    if a.get('tbFightData') is not None:
        if d.get('MaxFloor') and rooms >= int(d['MaxFloor']):
            _set(ctx, PASS + int(d['DifficultID']), _get(ctx, PASS + int(d['DifficultID'])) + 1)
        _set(ctx, S_DAILY, _get(ctx, S_DAILY) + 1)
        _store(ctx, str_sid, '')
        _set(ctx, enter_sid, 0)
        _set(ctx, run_sid, _get(ctx, run_sid) + 1)
    from . import quests
    quests.event(ctx, 14)
    return {'tbAward': award}

@rpc('Rogue3D_LevelSettlement')
def settle(ctx, a):
    return _finish(ctx, a, STR_RUN, S_ENTER, S_RUN, _get(ctx, S_DIFF))

@rpc('Rogue3D_SeasonLevelSettlement')
def settle_season(ctx, a):
    return _finish(ctx, a, STR_SEASON_RUN, SEASON_ENTER, SEASON_RUN, 0)

@rpc('Rogue3D_LevelReset')
def reset(ctx, a):
    _store(ctx, STR_RUN, ''); _set(ctx, S_ENTER, 0); _set(ctx, S_RUN, _get(ctx, S_RUN) + 1)
    return {}

@rpc('Rogue3D_SeasonLevelReset')
def reset_season(ctx, a):
    _store(ctx, STR_SEASON_RUN, ''); _set(ctx, SEASON_ENTER, 0); _set(ctx, SEASON_RUN, _get(ctx, SEASON_RUN) + 1)
    return {}

def _claim(ctx, ids):
    from . import quests
    q, ok, got = {r['ID']: r for r in gamedata.table('achievement/activity_quest') if 'ID' in r}, quest_ids(), []
    for i in ids or []:
        if int(i) in q and int(i) in ok:
            got += quests._claim(ctx, quests.G_QUEST, int(i), q[int(i)]) or []
    return got

@rpc('Rogue3D_GetQuestAward')
def quest_award(ctx, a):
    return {'tbAward': _claim(ctx, (a or {}).get('tbIdList'))}

@rpc('Rogue3D_GetSeasonQuestAward')
def season_quest_award(ctx, a):
    return {'tbAward': _claim(ctx, (a or {}).get('tbIdList'))}

@rpc('Rogue3D_GetLevelAward')
def level_award(ctx, a):
    rows, got = {r['Level']: r for r in _t('server_05_levelaward_list')}, []
    for lv in (a or {}).get('tbIdList') or []:
        lv = int(lv)
        sid, bit = AWARD + lv // 30, lv % 30
        r = rows.get(lv)
        if r and r.get('AwardList') and lv <= _get(ctx, S_LEVEL) and not _get(ctx, sid) >> bit & 1:
            _set(ctx, sid, _get(ctx, sid) | 1 << bit)
            x = r['AwardList']
            if rewards.grant(ctx, x[:4], x[4]):
                got.append(x[:5])
    return {'tbAward': got}

def _science(tid):
    return next((r for r in _t('server_02_science') if r.get('ID') == tid), None)

@rpc('Rogue3D_UpgradeTech')
def upgrade_tech(ctx, a):
    tid = int((a or {}).get('nTechId') or 0)
    sc = _science(tid)
    if not sc or not TECH < tid <= 300:
        return {'sErr': 'error.BadParam'}
    lvl = _get(ctx, tid)
    if lvl >= int(sc.get('MaxLevel') or 0):
        return {'sErr': 'tip.girlcard_break_max'}
    if sc.get('UnlockCondition') and not any(_get(ctx, int(u)) for u in sc['UnlockCondition']):
        return {'sErr': 'error.condition_limit'}
    if _get(ctx, tid + LOCK - TECH):
        return {'sErr': 'error.condition_limit'}
    lv = next((r for r in _t('server_06_sciencelevel') if r.get('ID') == sc['LevelList'][lvl]), {})
    cost = lv.get('Cost') or [25, 0]
    sid = int(cost[0]) * 2 + 1
    have = ctx.account.get_attr(rewards.CURRENCY_GROUP, sid)
    if have < int(cost[1]):
        return {'sErr': 'error.gold_not_enough'}
    ctx.account.set_attr(rewards.CURRENCY_GROUP, sid, have - int(cost[1])); ctx.sync.attr(rewards.CURRENCY_GROUP, sid, have - int(cost[1]))
    _set(ctx, tid, lvl + 1)
    return {}

@rpc('Rogue3D_RestrictTech')
def restrict_tech(ctx, a):
    a = a or {}
    tid, r = int(a.get('nTechId') or 0), int(a.get('nRestrict') or 0)
    if not _science(tid) or r > 1 or not _get(ctx, tid):
        return {'sErr': 'error.condition_limit'}
    _set(ctx, tid + LOCK - TECH, r)
    return {}

@rpc('Rogue3D_RecoverJourneySan')
def recover_san(ctx, a):
    _set(ctx, 2301, 100)
    return {}
