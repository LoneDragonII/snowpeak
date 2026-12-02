"""Farm War (plant tower defense, events 30 and 34): client FarmWarActivity/*.lua, UMG/FarmWar/*.
Attribute 164/1 season (farmwar/farmwarout, set at login while open); 165/skill = 1 grown skill node
(farmwarout_skill, paid with skill points = cash 54, which level rewards give); 169/buff = 1 seen, 2 bought in a level;
level attribute 21/level = best defence health % (bits 0-11) | best wave (bits 12-20), 22/level clears;
string attribute 104/level = the level's saved team (JSON). Plants unlock by their own conditions on the client
(cleared levels); the first clear of a level reports its UnlockPlant ones. Extreme growth (farmwarout_extreme) is a pair
of skills of which one can be grown.
"""
import json, random
from . import gamedata, rewards
from .handlers import rpc, GID_LEVEL, GID_PASS
from .features import open_row

GID, S_ACT, SKILL_GID, BUFF_GID, STR_GID = 164, 1, 165, 169, 104
SKILL_CASH = 54

def _set(ctx, gid, sid, v):
    if ctx.account.get_attr(gid, sid) != int(v):
        ctx.account.set_attr(gid, sid, int(v)); ctx.sync.attr(gid, sid, int(v)); ctx.dirty = True

def season_row():
    return open_row('farmwar/farmwarout', 'StartTime', 'EndTime')

def _act(ctx):
    return ctx.account.get_attr(GID, S_ACT)

def quest_ids():
    return {int(i) for i in (season_row() or {}).get('TaskID') or []}

def on_login(ctx):
    row = season_row()
    _set(ctx, GID, S_ACT, int(row['ID']) if row else 0)

@rpc('FarmWarLogic_CheckActOpen')
def check_open(ctx, a):
    from . import clock
    row = season_row()
    if not row:
        return {'bOpen': False}
    _set(ctx, GID, S_ACT, int(row['ID']))
    return {'bOpen': True, 'nId': int(row['ID']), 'nStartTime': clock.parse(row.get('StartTime')), 'nEndTime': clock.parse(row.get('EndTime'))}

# ---------- levels ----------
def _level(lid):
    return gamedata.by_id('farmwar/farmwarout_level').get(lid) or {}

def _buffs(ctx, a):
    for b in (a or {}).get('F') or []:
        if isinstance(b, list) and len(b) >= 2 and int(b[0]) > 0 and int(b[1]) > ctx.account.get_attr(BUFF_GID, int(b[0])):
            _set(ctx, BUFF_GID, int(b[0]), min(int(b[1]), 2))

@rpc('FarmWarLogic_EnterLevel')
def enter(ctx, a):
    seed = random.randint(1, 99999)
    ctx.session['farmwar'] = {'id': int((a or {}).get('nID') or 0), 'seed': seed}
    return {'nSeed': seed}

@rpc('FarmWarLogic_LevelFail')
def fail(ctx, a):
    ctx.session.pop('farmwar', None)
    _buffs(ctx, a)
    return {}

@rpc('FarmWarLogic_LevelSettlement')
def settlement(ctx, a):
    a = a or {}
    ctx.session.pop('farmwar', None)
    lid = int(a.get('nID') or 0)
    lv = _level(lid)
    if not lv:
        return {}
    acc = ctx.account
    first = acc.get_attr(GID_PASS, lid) == 0
    _set(ctx, GID_PASS, lid, acc.get_attr(GID_PASS, lid) + 1)
    rec = acc.get_attr(GID_LEVEL, lid)
    health = max(rec & 0xfff, min(max(0, int(a.get('H') or 0)), 0xfff))
    wave = max(rec >> 12 & 0x1ff, min(max(0, int(a.get('W') or 0)), 0x1ff))
    _set(ctx, GID_LEVEL, lid, (rec & ~0x1fffff) | health | wave << 12)
    _buffs(ctx, a)
    award = []
    if first:
        for x in lv.get('Rewards') or []:
            if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4]):
                award.append(x[:5])
    from . import quests
    quests.event(ctx, 14); quests.event(ctx, 2, 1, ('lvl', lid))
    return {'tbAward': award, 'tbNewPlant': list(lv.get('UnlockPlant') or []) if first else []}

@rpc('FarmWarLogic_UpdateFormation')
def update_formation(ctx, a):
    a = a or {}
    lid = int(a.get('nLevelId') or 0)
    if lid:
        s = json.dumps(a.get('tbTeam') or [], separators=(',', ':'))
        ctx.account.set_str_attr(STR_GID, lid, s); ctx.sync.str_attr(STR_GID, lid, s); ctx.dirty = True
    return {'nLevelId': lid}

# ---------- growth (skill nodes) ----------
def _skills(act):
    return {int(r['ID']): r for r in gamedata.table('farmwar/farmwarout_skill') if r.get('Schedule') == act}

def active(ctx, sid):
    return ctx.account.get_attr(SKILL_GID, sid) == 1

def _cond_ok(ctx, cond):
    for c in cond or []:
        if c and c[0] == 1 and ctx.account.get_attr(GID_PASS, int(c[1])) == 0:
            return False
        if c and c[0] == 2 and not active(ctx, int(c[1])):
            return False
    return True

def _points(ctx):
    return ctx.account.get_attr(rewards.CURRENCY_GROUP, SKILL_CASH * 2 + 1)

def _add_points(ctx, n):
    _set(ctx, rewards.CURRENCY_GROUP, SKILL_CASH * 2 + 1, _points(ctx) + n)

def _pair(act, sid):
    for r in gamedata.table('farmwar/farmwarout_extreme'):
        ids = r.get('SkillID') or []
        if r.get('Schedule') == act and sid in ids:
            return [i for i in ids if i != sid]
    return []

def _grow(ctx, sid):
    act = _act(ctx)
    row = _skills(act).get(sid)
    if not row or active(ctx, sid) or not _cond_ok(ctx, row.get('UnlockCondition')):
        return 'farmwar.farmwar_ui_04'
    if any(active(ctx, p) for p in _pair(act, sid)):
        return 'tip.congif_err'
    cost = int(row.get('ActiveCos') or 0)
    if _points(ctx) < cost:
        return 'tip.NotEnoughItem'
    _add_points(ctx, -cost)
    _set(ctx, SKILL_GID, sid, 1)
    return None

def _ungrow(ctx, sid):
    """Undo a grown node and every grown node that needs it; the points come back."""
    act = _act(ctx)
    skills = _skills(act)
    if not active(ctx, sid):
        return
    _set(ctx, SKILL_GID, sid, 0)
    _add_points(ctx, int((skills.get(sid) or {}).get('ActiveCos') or 0))
    for other, r in skills.items():
        if active(ctx, other) and any(c and c[0] == 2 and int(c[1]) == sid for c in r.get('UnlockCondition') or []):
            _ungrow(ctx, other)

def _develop_skills(act, dtype=None):
    out = []
    for r in gamedata.table('farmwar/farmwarout_develop'):
        if r.get('Schedule') == act and (dtype is None or r.get('Type') == dtype):
            out += [i for node in r.get('Node') or [] for i in node[1:] if 10000 <= int(i) < 20000]
    return out

def _extreme_skills(act):
    return [i for r in gamedata.table('farmwar/farmwarout_extreme') if r.get('Schedule') == act for i in r.get('SkillID') or []]

def _node_reply(a, err):
    a = a or {}
    out = {'nId': int(a.get('nId') or 0), 'nSkillId': int(a.get('nSkillId') or 0)}
    if err:
        out['sErr'] = err
    return out

@rpc('FarmWarLogic_ActiveGrowNode')
def active_node(ctx, a):
    return _node_reply(a, _grow(ctx, int((a or {}).get('nSkillId') or 0)))

@rpc('FarmWarLogic_ActiveLimitGrowNode')
def active_limit(ctx, a):
    return _node_reply(a, _grow(ctx, int((a or {}).get('nSkillId') or 0)))

@rpc('FarmWarLogic_ResetGrowNode')
def reset_node(ctx, a):
    _ungrow(ctx, int((a or {}).get('nSkillId') or 0))
    return _node_reply(a, None)

@rpc('FarmWarLogic_ResetLimitGrowNode')
def reset_limit_node(ctx, a):
    _ungrow(ctx, int((a or {}).get('nSkillId') or 0))
    return _node_reply(a, None)

@rpc('FarmWarLogic_ResetGrow')
def reset_grow(ctx, a):
    a = a or {}
    for sid in _develop_skills(_act(ctx), int(a['nType']) if a.get('nType') else None):
        _ungrow(ctx, int(sid))
    return {'nId': _act(ctx), 'nType': a.get('nType')}

@rpc('FarmWarLogic_ResetLimitGrow')
def reset_limit(ctx, a):
    for sid in _extreme_skills(_act(ctx)):
        _ungrow(ctx, int(sid))
    return {'nId': _act(ctx)}

@rpc('FarmWarLogic_SwitchLimitGrowNode')
def switch_limit(ctx, a):
    """Swap which skill of an extreme pair is grown (no cost: the points move with it)."""
    eid = int((a or {}).get('nId') or 0)
    row = next((r for r in gamedata.table('farmwar/farmwarout_extreme') if r.get('ID') == eid), None)
    ids = [int(i) for i in (row or {}).get('SkillID') or []]
    if len(ids) == 2 and active(ctx, ids[0]) != active(ctx, ids[1]):
        on, off = (ids[0], ids[1]) if active(ctx, ids[0]) else (ids[1], ids[0])
        _set(ctx, SKILL_GID, on, 0); _set(ctx, SKILL_GID, off, 1)
    return {'nId': eid}

@rpc('FarmWarLogic_GetQuestAward')
def quest_award(ctx, a):
    from . import quests
    q, ids, got = {r['ID']: r for r in gamedata.table('achievement/activity_quest') if 'ID' in r}, quest_ids(), []
    for i in (a or {}).get('tbIdList') or []:
        if int(i) in q and int(i) in ids:
            got += quests._claim(ctx, quests.G_QUEST, int(i), q[int(i)]) or []
    return {'tbAwardList': got}
