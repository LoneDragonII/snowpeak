"""Board-game events on the chess schedule (challenge/chess/chess): 1 grid chess (Chess/*, ChessLogic.lua),
2 and 4 Richman (Challenge/Chess/RichmanLogic.lua), 3 Richman Love (DLC/RichmanLove/RichManLoveLogic.lua).
The client plays the boards and saves them itself (string attributes 52/map and 12/..., through 1011/1012).
Attribute group 12: 0 open chess period, 1 rewards taken (bits), 2 maps entered (bits). Group 121 per map
(10 * map +): 1 money, 2 entered, 3 round, 4 fan items today, 5 games. Group 118 per girl (2 * girl +): 1 votes,
2 vote reward taken. Group 131: 1-25 endings unlocked, 26-50 endings liked, 51-75 ending rewards taken.
Richman results pay fan items (5,25,4,1) by rank (AwardMax), up to AwardDayMax a day; votes spend them.
Missions: the period's Daily / Weekly / Normal activity quests (quests.py).
"""
import json, random
from . import clock, gamedata, rewards
from .handlers import rpc
from .features import open_row

GID, MAP_GID, FANS_GID, END_GID = 12, 121, 118, 131
S_ACT, S_REWARD, S_ENTER = 0, 1, 2
FAN_ITEM = (5, 25, 4, 1)
DICE_CASH = 30

def _get(ctx, gid, sid):
    return ctx.account.get_attr(gid, sid)

def _set(ctx, gid, sid, v):
    if ctx.account.get_attr(gid, sid) != int(v):
        ctx.account.set_attr(gid, sid, int(v)); ctx.sync.attr(gid, sid, int(v)); ctx.dirty = True

def period():
    return open_row('challenge/chess/chess', 'BeginTime', 'EndTime')

def quest_lists():
    """(daily, weekly, normal) mission ids of the open period."""
    r = period() or {}
    return set(r.get('Daily') or []), set(r.get('Weekly') or []), set(r.get('Normal') or [])

def _open(ctx, want=None):
    r = period()
    if not r or (want and int(r['ID']) not in want):
        return {'bOpen': False}
    _set(ctx, GID, S_ACT, int(r['ID']))
    return {'bOpen': True, 'nId': int(r['ID']), 'nBeginTime': clock.parse(r.get('BeginTime')), 'nEndTime': clock.parse(r.get('EndTime'))}

@rpc('ChessLogic_CheckOpenAct')
def chess_open(ctx, a):
    return _open(ctx)

@rpc('RichmanLogic_CheckOpenAct')
def richman_open(ctx, a):
    return _open(ctx, {2, 4})

@rpc('RichManLoveLogic_CheckOpenAct')
def richman_love_open(ctx, a):
    return _open(ctx, {3})

def _enter(ctx, a):
    a = a or {}
    nid, map_id = int(a.get('nId') or 0), int(a.get('nMapId') or 0)
    first = 0 if _get(ctx, MAP_GID, map_id * 10 + 2) else 1
    _set(ctx, MAP_GID, map_id * 10 + 2, 1)
    _set(ctx, GID, S_ENTER, _get(ctx, GID, S_ENTER) | 1 << map_id)
    seed = random.randint(1, 99999)
    ctx.session['richman'] = seed
    return {'nId': nid, 'nMapId': map_id, 'nSeed': seed, 'First': first}

@rpc('ChessLogic_EnterMap')
def chess_enter(ctx, a):
    return _enter(ctx, a)

@rpc('RichmanLogic_EnterMap')
def richman_enter(ctx, a):
    return _enter(ctx, a)

@rpc('RichManLoveLogic_EnterMap')
def richman_love_enter(ctx, a):
    return _enter(ctx, a)

@rpc('RichManLoveLogic_EnterMapLog')
def richman_love_log(ctx, a):
    return {}

@rpc('ChessLogic_ChangeFormation')
def chess_formation(ctx, a):
    """The board team, read back by the client from string attribute 12/51 ([[id, trial?], ...])."""
    form = (a or {}).get('tbFormation') if isinstance(a, dict) else None
    if isinstance(form, list):
        v = json.dumps(form, separators=(',', ':'))
        ctx.account.set_str_attr(12, 51, v); ctx.sync.str_attr(12, 51, v); ctx.dirty = True
    return {}

@rpc('RichmanLogic_MapSettlement')
def richman_settlement(ctx, a):
    """A finished game: fan items by rank (chess AwardMax), within today's cap (AwardDayMax)."""
    a = a or {}
    map_id, rank = int(a.get('mapId') or 0), int(a.get('nRank') or 0)
    row = next((r for r in gamedata.table('challenge/chess/chess') if r.get('ID') == _get(ctx, GID, S_ACT)), {}) or period() or {}
    award = row.get('AwardMax') or []
    n = int(award[rank - 1]) if 0 < rank <= len(award) else 0
    today = sum(_get(ctx, MAP_GID, i * 10 + 4) for i in range(1, 5))
    n = max(0, min(n, int(row.get('AwardDayMax') or 9999) - today))
    if n:
        rewards.grant(ctx, FAN_ITEM, n)
        _set(ctx, MAP_GID, map_id * 10 + 4, _get(ctx, MAP_GID, map_id * 10 + 4) + n)
    _set(ctx, MAP_GID, map_id * 10 + 5, _get(ctx, MAP_GID, map_id * 10 + 5) + 1)
    return {'RewardNum': n}

@rpc('RichmanLogic_VoteGirl')
def vote(ctx, a):
    a = a or {}
    gid, n = int(a.get('nId') or 0), int(a.get('nNum') or 0)
    st = ctx.account.find_stack(*FAN_ITEM)
    if gid <= 0 or n <= 0 or not st or int(st.get('Count', 0)) < n:
        return {'sErr': 'ui.TxtRichUITxtfanstips'}
    rewards.take(ctx, FAN_ITEM, n)
    _set(ctx, FANS_GID, gid * 2 + 1, _get(ctx, FANS_GID, gid * 2 + 1) + n)
    return {'nId': gid, 'nNum': n}

@rpc('RichmanLogic_ReceiveVoteveReward')
def vote_reward(ctx, a):
    gid = int((a or {}).get('nId') or 0)
    row = next((r for r in gamedata.table('challenge/chess/chess_richmanawards') if r.get('Id') == gid), None)
    if not row or _get(ctx, FANS_GID, gid * 2 + 2) or _get(ctx, FANS_GID, gid * 2 + 1) < int(row.get('Vote') or 0):
        return {'tbAward': []}
    _set(ctx, FANS_GID, gid * 2 + 2, 1)
    g = row.get('Award') or []
    return {'tbAward': [list(g[:4]) + [1]] if len(g) >= 4 and rewards.grant(ctx, g[:4], 1) else []}

@rpc('RichManLoveLogic_QuickGetReward')
def missions(ctx, a):
    from . import quests
    q = {r['ID']: r for r in gamedata.table('achievement/activity_quest') if 'ID' in r}
    ids = set().union(*quest_lists())
    got = []
    for i in (a or {}).get('tbIdList') or []:
        if int(i) in q and int(i) in ids:
            got += quests._claim(ctx, quests.G_QUEST, int(i), q[int(i)]) or []
    return {'tbAwards': got}

# ---------- Richman Love ----------
@rpc('RichManLoveLogic_MapSettlement')
def love_settlement(ctx, a):
    map_id = int((a or {}).get('mapId') or 0)
    _set(ctx, MAP_GID, map_id * 10 + 5, _get(ctx, MAP_GID, map_id * 10 + 5) + 1)
    return {}

@rpc('RichManLoveLogic_UseDice')
def use_dice(ctx, a):
    sid = DICE_CASH * 2 + 1
    if _get(ctx, rewards.CURRENCY_GROUP, sid) > 0:
        _set(ctx, rewards.CURRENCY_GROUP, sid, _get(ctx, rewards.CURRENCY_GROUP, sid) - 1)
    return {}

@rpc('RichManLoveLogic_ReceiveDice')
def receive_dice(ctx, a):
    return {'tbAward': []}

@rpc('RichManLoveLogic_SettlementUnlockEnd')
def unlock_end(ctx, a):
    eid = int((a or {}).get('nId') or 0)
    if 0 < eid <= 25:
        _set(ctx, END_GID, eid, 1)
    return {}

@rpc('RichManLoveLogic_LikeEnd')
def like_end(ctx, a):
    eid = int((a or {}).get('nId') or 0)
    if 0 < eid <= 25 and _get(ctx, END_GID, eid):
        _set(ctx, END_GID, 25 + eid, 1)
    return {}

# ---------- grid chess (period 1) and its fights ----------
@rpc('chess.apply_get_reward')
def chess_reward(ctx, a):
    ctx.reply_api = 'chess.get_reward_callback'
    return []

@rpc('chess.apply_map_complete')
def chess_map_complete(ctx, a):
    if (a or {}).get('QuitGame'):
        ctx.reply_api = 'chess.quit_game'
        return {}
    ctx.reply_api = False
    return None

@rpc('chess.apply_on_map_save')
def chess_map_save(ctx, a):
    ctx.reply_api = False
    return None

@rpc('chess.client_operation_log')
def chess_log(ctx, a):
    ctx.reply_api = False
    return None

@rpc('Chess_EnterLevel')
def chess_level_enter(ctx, a):
    return {'nSeed': random.randint(1, 99999)}

@rpc('Chess_LevelFail')
def chess_level_fail(ctx, a):
    return {}

@rpc('Chess_LevelSettlement')
def chess_level_settlement(ctx, a):
    from . import quests
    quests.event(ctx, 14)
    return []
