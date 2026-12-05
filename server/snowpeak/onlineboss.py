"""Event online boss (the hub's boss button in events 5-12 and their reruns): client Launch/OnlineBoss/OnlineBoss.lua,
tables dlc/onlineboss/timelist (acts), level (solo levels), reward (damage rewards).

Offline the solo levels (timelist LevelList) are played; the act's team level (OnlineLevel) needs other players.
Attribute group 120: sid 1 act (timelist Id), sid 2 damage rewards claimed (bit per reward Id). Group 119
[level id]: best boss damage on that level (capped at the level's MaxDamage when it has one). Clears count in group 22
(Launch.GPASSID), which unlocks the next level (Condition [2, previous level]). A new act starts with fresh records.
OnlineBoss_CheckOpenAct sends the open act with its (event-pak re-dated) dates and the levels' dates.
Event missions "take part in the team level N times" (type 52) also count solo runs, as no team can form offline.
Team damage (client OnlineActivity: group 23, sid 10000 + (online id - 1) * 100 + 2, added to the total by the client)
is credited from the solo records instead: the share of the solo caps reached times what the damage rewards need beyond
them, so every damage reward of the acts with a team level (1-7) can be reached alone.
Rankings (ReqRankList / ReqRank "OnlineBossCoop_Rank<act>", gameserver.py) rank the player alone by rank_score.
"""
import random
from . import clock, gamedata, rewards
from .handlers import rpc, GID_PASS
from .features import open_row

GID, DMG_GID = 120, 119
ONLINE_GID, ONLINE_START, ONLINE_STEP, ONLINE_DAMAGE = 23, 10000, 100, 2
S_ACT, S_AWARD = 1, 2
T_TEAM_RUNS = 52

def _get(ctx, gid, sid):
    return ctx.account.get_attr(gid, sid)

def _set(ctx, gid, sid, v):
    v = int(v) & 0xffffffff
    if _get(ctx, gid, sid) != v:
        ctx.account.set_attr(gid, sid, v); ctx.sync.attr(gid, sid, v); ctx.dirty = True

def _end(r):
    return max(clock.parse(r.get('EndTime')) or 0, clock.parse(r.get('AwardTime')) or 0)

def open_act():
    now, best = clock.now(), None
    for r in gamedata.table('dlc/onlineboss/timelist'):
        a = clock.parse(r.get('StartTime'))
        if a and a <= now < _end(r) and (not best or a >= clock.parse(best.get('StartTime'))):
            best = r
    return best

def _levels(row):
    return [int(i) for i in (row or {}).get('LevelList') or []]

def _team_sid(row):
    n = int((row or {}).get('OnlineLevel') or 0)
    return ONLINE_START + (n - 1) * ONLINE_STEP + ONLINE_DAMAGE if n > 0 else 0

def team_credit(account, row):
    lv = gamedata.by_id('dlc/onlineboss/level')
    caps = [(lid, int((lv.get(lid) or {}).get('MaxDamage') or 0)) for lid in _levels(row)]
    if not _team_sid(row) or any(c <= 0 for _, c in caps):
        return 0
    need = max((int(r.get('Damage') or 0) for r in gamedata.table('dlc/onlineboss/reward') if r.get('ActId') == row['Id']), default=0)
    cap = sum(c for _, c in caps)
    got = sum(min(account.get_attr(DMG_GID, lid), c) for lid, c in caps)
    return max(0, need - cap) * got // cap if cap else 0

def _sync_team(ctx, row):
    sid = _team_sid(row)
    if sid:
        _set(ctx, ONLINE_GID, sid, team_credit(ctx.account, row))

def ensure(ctx):
    row = open_act()
    if not row:
        return None
    if _get(ctx, GID, S_ACT) != row['Id']:
        _set(ctx, GID, S_ACT, row['Id']); _set(ctx, GID, S_AWARD, 0)
        for lid in _levels(row):
            _set(ctx, DMG_GID, lid, 0)
    _sync_team(ctx, row)
    return row

def total_damage(account):
    row = next((r for r in gamedata.table('dlc/onlineboss/timelist') if r.get('Id') == account.get_attr(GID, S_ACT)), None)
    sid = _team_sid(row)
    return sum(account.get_attr(DMG_GID, lid) for lid in _levels(row)) + (account.get_attr(ONLINE_GID, sid) if sid else 0)

def rank_score(account):
    return total_damage(account)

@rpc('OnlineBoss_CheckOpenAct')
def check_open(ctx, a):
    row = ensure(ctx)
    if not row:
        return {'bOpen': False}
    lv = gamedata.by_id('dlc/onlineboss/level')
    out = {'bOpen': True, 'nId': row['Id'], 'nStartTime': clock.parse(row.get('StartTime')),
           'nEndTime': clock.parse(row.get('EndTime')), 'nAwardTime': _end(row),
           'tbLevel': [[lid, clock.parse(lv[lid].get('StartTime')) or 0, clock.parse(lv[lid].get('EndTime')) or _end(row)]
                       for lid in _levels(row) if lid in lv]}
    if row.get('RankTime'):
        out['nRankTime'] = clock.parse(row['RankTime'])
    return out

@rpc('OnlineBoss_EnterLevel')
def enter_level(ctx, a):
    lid = int((a or {}).get('nID') or 0)
    if lid not in gamedata.by_id('dlc/onlineboss/level'):
        return {'sErr': 'ui.TxtNotOpen'}
    ensure(ctx)
    seed = random.randint(1, 99999)
    ctx.session['onlineboss'] = {'id': lid, 'seed': seed}
    return {'nSeed': seed}

def _record(ctx, lid, damage):
    cap = int((gamedata.by_id('dlc/onlineboss/level').get(lid) or {}).get('MaxDamage') or 0)
    damage = max(0, int(damage or 0))
    if cap > 0:
        damage = min(damage, cap)
    if damage > _get(ctx, DMG_GID, lid):
        _set(ctx, DMG_GID, lid, damage)

@rpc('OnlineBoss_LevelSettlement')
def settlement(ctx, a):
    a = a or {}
    lid = int(a.get('nID') or 0)
    lv = gamedata.by_id('dlc/onlineboss/level').get(lid)
    ctx.session.pop('onlineboss', None)
    if not lv:
        return [[], [], []]
    ensure(ctx)
    _record(ctx, lid, a.get('nAllDamage'))
    _sync_team(ctx, ensure(ctx))
    if a.get('bSuccess') or int(lv.get('MaxDamage') or 0) < 0:
        n = _get(ctx, GID_PASS, lid) + 1
        _set(ctx, GID_PASS, lid, n)
    from . import quests
    quests.event(ctx, 14)
    quests.event(ctx, T_TEAM_RUNS)
    return [[], [], []]

@rpc('OnlineBoss_LevelFail')
def level_fail(ctx, a):
    ctx.session.pop('onlineboss', None)
    ctx.reply_api = False
    return None

@rpc('OnlineBoss_DamageAward')
def damage_award(ctx, a):
    row = ensure(ctx)
    if not row:
        return {'tbAwardList': []}
    table = {r['Id']: r for r in gamedata.table('dlc/onlineboss/reward') if r.get('ActId') == row['Id']}
    total, flags, got = total_damage(ctx.account), _get(ctx, GID, S_AWARD), []
    for i in (a or {}).get('tbIdList') or []:
        r = table.get(int(i))
        if not r or not 0 <= int(i) <= 30 or flags >> int(i) & 1 or total < int(r.get('Damage') or 0):
            continue
        flags |= 1 << int(i)
        for x in r.get('Rewards') or []:
            if len(x) >= 5 and rewards.grant(ctx, x[:4], int(x[4])):
                got.append(list(x[:5]))
    _set(ctx, GID, S_AWARD, flags)
    return {'tbAwardList': got}
