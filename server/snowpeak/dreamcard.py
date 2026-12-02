"""Dream Card ("Lucky" board-and-card roguelike, event 26 and its rerun): client DLC/DreamCard/*.lua, UMG/Lucky/*.
The client plays a run and saves it itself (DreamCard_UpdateData: string attributes 62/id, cards 1-600, game 601-604).
Attribute group 152: 0 open challenge period (dlc/DreamCard/chall_time); per level 10 * level + 1 clears, +2 highest
difficulty cleared, +3 stars (3 bits per difficulty), +4 first-clear rewards taken (bit = difficulty), +4 + difficulty
best score. 153/id star or score reward claimed; 154/id card, treasure or talent unlocked; talent points = cash 52.
Level types: 1 story levels (levellist + level_reward: cards unlocked, talent points), 2 challenge (scores,
chall_reward), 3 endless.
"""
import json, random
from . import clock, gamedata, rewards
from .handlers import rpc

DATA_GID, LEVEL_GID, REWARD_GID, UNLOCK_GID = 62, 152, 153, 154
SUB = 10
MOON = 52
ORDINARY, CHALLENGE, ENDLESS = 1, 2, 3

def _get(ctx, gid, sid):
    return ctx.account.get_attr(gid, sid)

def _set(ctx, gid, sid, v):
    if _get(ctx, gid, sid) != int(v):
        ctx.account.set_attr(gid, sid, int(v)); ctx.sync.attr(gid, sid, int(v)); ctx.dirty = True

def _open(table, start='StartTime', end='EndTime'):
    now = clock.now()
    return [r for r in gamedata.table(table)
            if (clock.parse(r.get(start)) or 0) <= now and (not r.get(end) or now < (clock.parse(r.get(end)) or 0))]

def quest_ids():
    return {int(i) for r in _open('dlc/DreamCard/activity') for i in r.get('MissionID') or []}

def _level_row(lid, ltype, diff):
    if ltype == ORDINARY:
        return next((r for r in gamedata.table('dlc/DreamCard/levellist') if r.get('LevelListID') == lid and (r.get('HardStage') or 0) == diff), None)
    if ltype == CHALLENGE:
        return next((r for r in gamedata.table('dlc/DreamCard/challenge') if r.get('ChallengeId') == lid and (r.get('HardStage') or 0) == diff), None)
    return next((r for r in gamedata.table('dlc/DreamCard/endless') if r.get('EndlessID') == lid), None)

@rpc('DreamCard_CheckOpen')
def check_open(ctx, a):
    kinds = []
    if _open('dlc/DreamCard/activity'):
        kinds.append(ORDINARY)
    chall = _open('dlc/DreamCard/chall_time')
    if chall:
        kinds.append(CHALLENGE)
        _set(ctx, LEVEL_GID, 0, int(chall[-1]['ChallTimeID']))
    if _open('dlc/DreamCard/endless'):
        kinds.append(ENDLESS)
    return {'tbID': kinds}

@rpc('DreamCard_EnterLevel')
def enter(ctx, a):
    a = a or {}
    seed = random.randint(1, 99999)
    ctx.session['dreamcard'] = seed
    return {'nID': int(a.get('nID') or 0), 'nDiff': int(a.get('nDiff') or 0), 'nType': int(a.get('nType') or 0), 'nSeed': seed}

def _record_score(ctx, lid, diff, score):
    sid = SUB * lid + 4 + max(1, diff)
    if score > _get(ctx, LEVEL_GID, sid):
        _set(ctx, LEVEL_GID, sid, min(score, 0x7fffffff))
        return True
    return False

def _finish(ctx, a, won):
    a = a or {}
    lid, ltype, diff = int(a.get('nID') or 0), int(a.get('nType') or 0), int(a.get('nDiff') or 0)
    out = {'nID': lid, 'nType': ltype, 'nDiff': diff, 'NewRecord': False}
    if not lid or not _level_row(lid, ltype, diff):
        return out
    if won:
        _set(ctx, LEVEL_GID, SUB * lid + 1, _get(ctx, LEVEL_GID, SUB * lid + 1) + 1)
        if diff > _get(ctx, LEVEL_GID, SUB * lid + 2):
            _set(ctx, LEVEL_GID, SUB * lid + 2, diff)
    if ltype == ORDINARY and won:
        d = max(1, diff)
        stars = int(a.get('nStarValue') or 0) & 7
        _set(ctx, LEVEL_GID, SUB * lid + 3, _get(ctx, LEVEL_GID, SUB * lid + 3) | stars << (d - 1) * 3)
        first = _get(ctx, LEVEL_GID, SUB * lid + 4)
        rid = _level_row(lid, ltype, diff).get('RewardID')
        if not first >> d & 1 and rid:
            _set(ctx, LEVEL_GID, SUB * lid + 4, first | 1 << d)
            rw = next((r for r in gamedata.table('dlc/DreamCard/level_reward') if r.get('RewardID') == rid), {})
            for card in rw.get('CardUnlock') or []:
                _set(ctx, UNLOCK_GID, int(card), 1)
            moon = rw.get('MoonNum') or []
            if len(moon) >= 2 and int(moon[1]) > 0:
                sid = int(moon[0]) * 2 + 1
                _set(ctx, rewards.CURRENCY_GROUP, sid, _get(ctx, rewards.CURRENCY_GROUP, sid) + int(moon[1]))
            out['nRewardID'] = int(rid)
    elif ltype in (CHALLENGE, ENDLESS):
        out['NewRecord'] = _record_score(ctx, lid, diff, max(0, int(a.get('nScore') or 0)))
    if won:
        from . import quests
        quests.event(ctx, 14)
    return out

@rpc('DreamCard_LevelSettlement')
def settlement(ctx, a):
    ctx.session.pop('dreamcard', None)
    return _finish(ctx, a, True)

@rpc('DreamCard_LevelFail')
def fail(ctx, a):
    ctx.session.pop('dreamcard', None)
    return _finish(ctx, a, False)

@rpc('DreamCard_EndlessLevelSettlement')
def endless_settlement(ctx, a):
    """Ending a saved endless run from the map: its score is in the saved game (string attribute 62/601)."""
    a = dict(a or {})
    try:
        a['nScore'] = int((json.loads(ctx.account.get_str_attr(DATA_GID, 601) or '{}') or {}).get('nScore') or 0)
    except (ValueError, TypeError, AttributeError):
        a['nScore'] = 0
    ctx.reply_api = 'DreamCard_LevelSettlement'
    return _finish(ctx, a, True)

@rpc('DreamCard_LevelOut')
def level_out(ctx, a):
    ctx.session.pop('dreamcard', None)
    return {}

# ---------- the client's own run save ----------
def _store(ctx, entries):
    for e in entries if isinstance(entries, list) else []:
        if isinstance(e, dict) and str(e.get('id', '')).lstrip('-').isdigit():
            d = e.get('data')
            s = d if isinstance(d, str) else json.dumps(d, separators=(',', ':'), ensure_ascii=False)
            ctx.account.set_str_attr(DATA_GID, int(e['id']), s); ctx.sync.str_attr(DATA_GID, int(e['id']), s); ctx.dirty = True

@rpc('DreamCard_UpdateData')
def update_data(ctx, a):
    _store(ctx, a)
    return {}

@rpc('DreamCard_UpdateData3')
def update_data3(ctx, a):
    _store(ctx, a)
    return {}

@rpc('DreamCard_CleanData')
def clean_data(ctx, a):
    for sid in range(1, 605):
        if ctx.account.get_str_attr(DATA_GID, sid):
            ctx.account.set_str_attr(DATA_GID, sid, ''); ctx.sync.str_attr(DATA_GID, sid, ''); ctx.dirty = True
    return {}

# ---------- talents ----------
def _talents():
    return {int(r['TalentID']): r for r in gamedata.table('dlc/DreamCard/talent') if r.get('TalentID')}

def _moon(ctx):
    return _get(ctx, rewards.CURRENCY_GROUP, MOON * 2 + 1)

@rpc('DreamCard_UnlockTalent')
def unlock_talent(ctx, a):
    tid = int((a or {}).get('nID') or 0)
    t = _talents().get(tid)
    if not t or _get(ctx, UNLOCK_GID, tid) or (t.get('Condition') and not _get(ctx, UNLOCK_GID, int(t['Condition']))):
        return {'sErr': 'ui.TxtLucky.talentTip'}
    cost = int(t.get('MoonNum') or 0)
    if _moon(ctx) < cost:
        return {'sErr': 'ui.TxtLucky.talentNum'}
    _set(ctx, rewards.CURRENCY_GROUP, MOON * 2 + 1, _moon(ctx) - cost)
    _set(ctx, UNLOCK_GID, tid, 1)
    return {'nID': tid}

@rpc('DreamCard_ResetTalent')
def reset_talent(ctx, a):
    """Reset a talent tab (nTab), or one talent and those after it (nID): the points come back."""
    a, talents = a or {}, _talents()
    if a.get('nID'):
        todo, drop = [int(a['nID'])], set()
        while todo:
            t = todo.pop()
            if t not in drop:
                drop.add(t); todo += [i for i, r in talents.items() if r.get('Condition') == t]
    else:
        drop = {i for i, r in talents.items() if r.get('Tab') == a.get('nTab')}
    back = 0
    for tid in drop:
        if _get(ctx, UNLOCK_GID, tid):
            _set(ctx, UNLOCK_GID, tid, 0); back += int(talents[tid].get('MoonNum') or 0)
    _set(ctx, rewards.CURRENCY_GROUP, MOON * 2 + 1, _moon(ctx) + back)
    return {}

# ---------- rewards ----------
def _grant_all(ctx, rw):
    rw = [rw] if rw and not isinstance(rw[0], list) else rw or []
    return [x[:5] for x in rw if len(x) >= 5 and rewards.grant(ctx, x[:4], x[4])]

def stars(ctx):
    total = 0
    for r in gamedata.table('dlc/DreamCard/levellist'):
        lid, d = int(r.get('LevelListID') or 0), max(1, int(r.get('HardStage') or 1))
        total += bin(_get(ctx, LEVEL_GID, SUB * lid + 3) >> (d - 1) * 3 & 7).count('1')
    return total

def chall_score(ctx, period):
    row = next((r for r in gamedata.table('dlc/DreamCard/chall_time') if r.get('ChallTimeID') == period), {})
    best = {}
    for r in gamedata.table('dlc/DreamCard/challenge'):
        lid = int(r.get('ChallengeId') or 0)
        if lid in (row.get('ChallengeID') or []):
            best[lid] = max(best.get(lid, 0), _get(ctx, LEVEL_GID, SUB * lid + 4 + max(1, int(r.get('HardStage') or 1))))
    return sum(best.values())

@rpc('DreamCard_QuickGetStarReward')
def star_reward(ctx, a):
    have, got = stars(ctx), []
    rows = {int(r['MessID']): r for r in gamedata.table('dlc/DreamCard/star_reward') if r.get('MessID')}
    for mid in (a or {}).get('tbIdList') or []:
        r = rows.get(int(mid))
        if r and not _get(ctx, REWARD_GID, int(mid)) and have >= int(r.get('NeedScore') or 0):
            _set(ctx, REWARD_GID, int(mid), 1); got += _grant_all(ctx, r.get('Rewards'))
    return {'tbAwards': got}

@rpc('DreamCard_QuickGetScoreReward')
def score_reward(ctx, a):
    a = a or {}
    period = int(a.get('nId') or 0)
    have, got = chall_score(ctx, period), []
    rows = {int(r['MessID']): r for r in gamedata.table('dlc/DreamCard/chall_reward') if r.get('ChallTimeID') == period}
    for mid in a.get('tbIdList') or []:
        r = rows.get(int(mid))
        if r and not _get(ctx, REWARD_GID, int(mid)) and have >= int(r.get('NeedScore') or 0):
            _set(ctx, REWARD_GID, int(mid), 1); got += _grant_all(ctx, r.get('Rewards'))
    return {'tbAwards': got}

@rpc('DreamCard_QuickGetReward')
def mission_reward(ctx, a):
    from . import quests
    q, ids, got = {r['ID']: r for r in gamedata.table('achievement/activity_quest') if 'ID' in r}, quest_ids(), []
    for i in (a or {}).get('tbIdList') or []:
        if int(i) in q and int(i) in ids:
            got += quests._claim(ctx, quests.G_QUEST, int(i), q[int(i)]) or []
    return {'tbAwards': got}
