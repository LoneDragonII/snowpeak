"""Alien Defense ("Mow" tower defense, events 27, 32 and 35): client DLC/AlienDefense/*.lua, UMG/Mow/*.
Attribute group 143 (client AlienDefense.lua): 1 season (dlc/AlienDefense/alienlist, set at login while open), 2 score,
3/4 score rewards claimed (bits 1-30 / 31-60), 5 partners in the team (pal1 | pal2 << 16), 6 endless best
(score 0-15 | wave 16-31), 7 girl in the team; per partner (1-20): kills by level type 10+, clears per level 111+
(8 bits each), unlock bits 251+ (0 partner, 2 extra upgrade, 4 extra passive; odd bits = seen), bought skill levels
301+ (4 bits per skill); per girl (1-10) the same from 351/451/551 and skill uses 601+.
The server keeps the counts at settlement and unlocks partners, girls and skills whose conditions are met
(aliendefense_pal_main / aliendefense_girl Condition*: {1, level, clears[, 1 = with this partner]},
{2, level type (0 = all), kills}, {3, level type, clears with it}, {4, girl skill uses}).
"""
import math, random
from . import gamedata, rewards
from .handlers import rpc, GID_LEVEL, GID_PASS
from .features import open_row

GID = 143
S_ACT, S_SCORE, S_AWARD, S_AWARD2, S_PAL, S_MAX, S_GIRL = 1, 2, 3, 4, 5, 6, 7
PAL = dict(kill=10, passes=111, unlock=251, num=20)
GIRL = dict(kill=351, passes=451, unlock=551, num=10)
COST_SKILL, GIRL_SKILL = 301, 601
TYPES = 5

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    v = int(v) & 0xffffffff
    if _get(ctx, sid) != v:
        ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v); ctx.dirty = True

def _season_row(ctx):
    return next((r for r in gamedata.table('dlc/AlienDefense/alienlist') if r.get('Id') == _get(ctx, S_ACT)), {})

def _levels(row):
    return [i for lst in row.get('LevelList') or [] for i in lst]

def _pals(act):
    return {int(r['Id']): r for r in gamedata.table('dlc/AlienDefense/aliendefense_pal_main') if r.get('SeasonID') == act}

def _girls(act):
    return {int(r['Id']): r for r in gamedata.table('dlc/AlienDefense/aliendefense_girl') if r.get('SeasonID') == act}

def quest_ids():
    row = open_row('dlc/AlienDefense/alienlist', 'StartTime', 'EndTime') or {}
    return {int(i) for k in ('DailyMission', 'WeeklyMission', 'NormalMission') for i in row.get(k) or []}

# ---------- per partner / girl counters (same layout as the client) ----------
def _kill_sid(k, idx, ltype):
    return idx + k['kill'] + (ltype - 1) * k['num']

def kills(ctx, k, idx, ltype):
    if ltype == 0:
        return sum(kills(ctx, k, idx, t) for t in range(1, TYPES + 1))
    return _get(ctx, _kill_sid(k, idx, ltype)) if 0 < idx <= k['num'] and ltype <= TYPES else 0

def _pass_slot(ctx, k, lid, idx):
    li = _levels(_season_row(ctx))
    if lid not in li or not 0 < idx <= k['num']:
        return None
    step = math.ceil(k['num'] / 4)
    return k['passes'] + li.index(lid) * step + idx // 4, (idx - 1) % 4 * 8

def passes_with(ctx, k, lid, idx):
    s = _pass_slot(ctx, k, lid, idx)
    return _get(ctx, s[0]) >> s[1] & 0xff if s else 0

def _add_pass(ctx, k, lid, idx):
    s = _pass_slot(ctx, k, lid, idx)
    if s and passes_with(ctx, k, lid, idx) < 0xff:
        _set(ctx, s[0], _get(ctx, s[0]) + (1 << s[1]))

def unlocked(ctx, k, idx, typ):
    return _get(ctx, k['unlock'] + idx) >> ((typ - 1) * 2) & 1

def _met(ctx, k, idx, cond):
    if not cond:
        return True
    c = cond[0] if isinstance(cond[0], list) else cond
    if c[0] == 1:
        lid, n = int(c[1]), int(c[2]) if len(c) > 2 else 1
        have = passes_with(ctx, k, lid, idx) if len(c) > 3 and c[3] == 1 else ctx.account.get_attr(GID_PASS, lid)
        return have >= n
    if c[0] == 2:
        return kills(ctx, k, idx, int(c[1])) >= int(c[2])
    if c[0] == 3:
        lists, t = _season_row(ctx).get('LevelList') or [], int(c[1])
        return sum(passes_with(ctx, k, l, idx) for l in (lists[t - 1] if 0 < t <= len(lists) else [])) >= int(c[2])
    if c[0] == 4:
        return k is GIRL and _get(ctx, GIRL_SKILL + idx - 1) >= int(c[1])
    return True

def refresh_unlocks(ctx):
    """Unlock what the counters now allow; returns (new partners, new girls)."""
    act, new_pal, new_girl = _get(ctx, S_ACT), [], []
    for k, rows, keys, new in ((PAL, _pals(act), ('Condition', 'ExtraUpgrade01Condition', 'ExtraPassive01Condition'), new_pal),
                               (GIRL, _girls(act), ('Condition', 'SkillCondition1', 'SkillCondition2'), new_girl)):
        for idx, r in rows.items():
            if k is PAL and r.get('Pal_Type') == 3:          # combined partners: the client derives them
                continue
            for typ, key in enumerate(keys, 1):
                if not unlocked(ctx, k, idx, typ) and (typ == 1 or unlocked(ctx, k, idx, 1)) and _met(ctx, k, idx, r.get(key)):
                    _set(ctx, k['unlock'] + idx, _get(ctx, k['unlock'] + idx) | 1 << ((typ - 1) * 2))
                    if typ == 1 and r.get(key):
                        new.append(idx)
    return new_pal, new_girl

def on_login(ctx):
    row = open_row('dlc/AlienDefense/alienlist', 'StartTime', 'EndTime')
    act = int(row['Id']) if row else 0
    if act and _get(ctx, S_ACT) != act:
        old = _get(ctx, S_ACT)
        _set(ctx, S_ACT, act)
        if old:                                               # a new season: its score and score rewards start over
            for sid in (S_SCORE, S_AWARD, S_AWARD2, S_MAX):
                _set(ctx, sid, 0)
    if act:
        refresh_unlocks(ctx)

# ---------- levels ----------
@rpc('AlienDefense_EnterLevel')
def enter(ctx, a):
    seed = random.randint(1, 99999)
    ctx.session['alien'] = {'id': int((a or {}).get('nID') or 0), 'seed': seed}
    return {'nSeed': seed}

@rpc('AlienDefense_LevelFail')
def fail(ctx, a):
    ctx.session.pop('alien', None)
    return {}

@rpc('AlienDefense_LevelSettlement')
def settlement(ctx, a):
    a = a or {}
    ctx.session.pop('alien', None)
    lid = int(a.get('nID') or 0)
    lv = gamedata.by_id('dlc/AlienDefense/Aliendefense_level').get(lid)
    if not lv:
        return {}
    ltype, acc = int(lv.get('LevelType') or 1), ctx.account
    passes = acc.get_attr(GID_PASS, lid) + 1
    acc.set_attr(GID_PASS, lid, passes); ctx.sync.attr(GID_PASS, lid, passes)
    flags = acc.get_attr(GID_LEVEL, lid) | 1 << 8
    acc.set_attr(GID_LEVEL, lid, flags); ctx.sync.attr(GID_LEVEL, lid, flags); ctx.dirty = True
    pal = _get(ctx, S_PAL)
    for idx in {pal & 0xffff, pal >> 16} - {0}:
        _add_pass(ctx, PAL, lid, idx)
    kill = a.get('tbKillInfo') or {}
    for k, n in (kill.items() if isinstance(kill, dict) else enumerate(kill, 1)):
        idx, n = int(k), int(n or 0)
        if n > 0 and 0 < idx <= PAL['num'] and 0 < ltype <= TYPES:
            _set(ctx, _kill_sid(PAL, idx, ltype), _get(ctx, _kill_sid(PAL, idx, ltype)) + n)
    girl = _get(ctx, S_GIRL)
    if 0 < girl <= GIRL['num']:
        _add_pass(ctx, GIRL, lid, girl)
        if int(a.get('nGirlKillNum') or 0) > 0 and 0 < ltype <= TYPES:
            _set(ctx, _kill_sid(GIRL, girl, ltype), _get(ctx, _kill_sid(GIRL, girl, ltype)) + int(a['nGirlKillNum']))
        if int(a.get('nGirlSkillNum') or 0) > 0:
            _set(ctx, GIRL_SKILL + girl - 1, _get(ctx, GIRL_SKILL + girl - 1) + int(a['nGirlSkillNum']))
    if ltype == 3:
        score, wave = max(0, int(a.get('nScore') or 0)), max(0, int(a.get('nWave') or 0))
        _set(ctx, S_SCORE, _get(ctx, S_SCORE) + score)
        best = _get(ctx, S_MAX)
        top = max(best & 0xffff, min(score, int(lv.get('Scorelimit') or 0xffff), 0xffff))
        _set(ctx, S_MAX, top | max(best >> 16, min(wave, 0xffff)) << 16)
    new_pal, new_girl = refresh_unlocks(ctx)
    from . import quests
    quests.event(ctx, 14); quests.event(ctx, 2, 1, ('lvl', lid))
    return {'tbUnlockPal': new_pal, 'tbUnlockGirl': new_girl}

# ---------- team, flags, skills ----------
@rpc('AlienDefense_SaveFightPal')
def save_pal(ctx, a):
    ids = [int(i) for i in (a or {}).get('tbPalIdx') or [] if int(i) > 0][:2]
    _set(ctx, S_PAL, (ids[0] if ids else 0) | (ids[1] if len(ids) > 1 else 0) << 16)
    return {}

@rpc('AlienDefense_SaveFightGirl')
def save_girl(ctx, a):
    _set(ctx, S_GIRL, max(0, int((a or {}).get('nGirlId') or 0)))
    return {}

@rpc('AlienDefense_SetPalFlag')
def set_flag(ctx, a):
    for f in (a if isinstance(a, list) else (a or {}).values()):
        if isinstance(f, dict) and f.get('nIdx') and f.get('nType'):
            k = GIRL if f.get('bGirl') else PAL
            sid = k['unlock'] + int(f['nIdx'])
            _set(ctx, sid, _get(ctx, sid) | 1 << ((int(f['nType']) - 1) * 2 + 1))
    return {}

@rpc('AlienDefense_UpgradeSkill')
def upgrade_skill(ctx, a):
    """Bought partner skills (ExtraPassive02-04, nSkillIdx 1-3): each level costs ExtraPassive0xCost[level] = {cash, n}."""
    a = a or {}
    pal, skill = int(a.get('nPalIdx') or 0), int(a.get('nSkillIdx') or 0)
    row = _pals(_get(ctx, S_ACT)).get(pal) or {}
    levels, costs = row.get(f'ExtraPassive0{skill + 1}') or [], row.get(f'ExtraPassive0{skill + 1}Cost') or []
    sid = COST_SKILL + pal
    cur = _get(ctx, sid) >> ((skill - 1) * 4) & 0xf if 1 <= skill <= 3 else 0
    if not (1 <= skill <= 3) or not unlocked(ctx, PAL, pal, 1) or cur >= len(levels):
        return {'sErr': 'tip.NotEnoughItem'}
    cost = costs[cur] if cur < len(costs) else None
    if cost:
        csid, n = int(cost[0]) * 2 + 1, int(cost[1])
        have = ctx.account.get_attr(rewards.CURRENCY_GROUP, csid)
        if have < n:
            return {'sErr': 'tip.NotEnoughItem'}
        ctx.account.set_attr(rewards.CURRENCY_GROUP, csid, have - n); ctx.sync.attr(rewards.CURRENCY_GROUP, csid, have - n)
    _set(ctx, sid, _get(ctx, sid) + (1 << ((skill - 1) * 4)))
    return {'nPalIdx': pal, 'nSkillIdx': skill}

# ---------- rewards ----------
def _claim_score(ctx, idx, row):
    sid, bit = (S_AWARD, idx) if idx <= 30 else (S_AWARD2, idx - 30)
    if _get(ctx, sid) >> bit & 1 or _get(ctx, S_SCORE) < int(row.get('NeedScore') or 0):
        return None
    got = [x[:5] for x in row.get('ScoreAward') or [] if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4])]
    _set(ctx, sid, _get(ctx, sid) | 1 << bit)
    return got

@rpc('AlienDefense_GetScoreAward')
def score_award(ctx, a):
    want, act, got = int((a or {}).get('nIdx') or 0), _get(ctx, S_ACT), []
    for r in gamedata.table('dlc/AlienDefense/alienaward'):
        if r.get('SeasonID') == act and (want == 0 or r.get('Index') == want):
            got += _claim_score(ctx, int(r['Index']), r) or []
    return {'tbAward': got}

@rpc('AlienDefense_GetQuestAward')
def quest_award(ctx, a):
    from . import quests
    q, ids, got = {r['ID']: r for r in gamedata.table('achievement/activity_quest') if 'ID' in r}, quest_ids(), []
    for i in (a or {}).get('tbIdList') or []:
        if int(i) in q and int(i) in ids:
            got += quests._claim(ctx, quests.G_QUEST, int(i), q[int(i)]) or []
    return {'tbAwardList': got}
