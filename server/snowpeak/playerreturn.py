"""The returning-player event (client Activity/PlayerReturn.lua, UMG ActivityReturn; tables activity/player_return/return,
return_reward, return_sign; one activity of Class player_return per event period, e.g. 19, 41 ... 604).

Trigger (at login, like the official server): the account was away FirstOfflineDay (14) days the first time, OfflineDay
(28) days later on, at most once every IntervalDay (42) days, and a player_return activity is open now (the chosen
event's own one, re-dated by the event pak). The previous login is Player.LastLoginTime before this login updates it.
Attribute group 0: 15 the running return activity, 16 when it was triggered. Activity DIY data (attribute group 50,
sid = activity * 10 + pos + 2, Activity.GetDiyTaskId): 1 start time, 2 sign-in days (bits 0-7) | days claimed
(bits 8-15), 3 level at the trigger, 4 welcome reward taken, 5 protection days (0), 6 the day of the last sign-in
counted (Snowpeak). It runs ActiveDay (14) days from the start; every login day in that time adds a sign-in day.
PlayerReturn_GetReward {nId, nType}: 1 the welcome reward (FirstReward) once, 2 every signed and unclaimed day of
return_sign, 3 the staged missions (AchieveId: one list of activity quests per day; bQuick = every finished one of
the stages open so far, else missionId); the reply's tbSignDay lists the sign-in days just claimed (the sign-in tab
marks them). Missions of Type 62 count their Param quests that are claimed.
"""
from . import clock, gamedata, rewards
from .handlers import rpc

G_PLAYER, S_ACT, S_LAST = 0, 15, 16
D_START, D_SIGN, D_LEVEL, D_FIRST, D_PROTECT, D_SIGNDAY = 1, 2, 3, 4, 5, 6
DAY = 86400
T_SUBQUESTS = 62

def _conf(aid):
    return next((r for r in gamedata.table('activity/player_return/return') if r.get('ActId') == aid), None)

def _reward_conf(aid):
    return next((r for r in gamedata.table('activity/player_return/return_reward') if r.get('ActId') == aid), None)

def _sign_conf(aid):
    return {int(r['DayId']): r.get('SignReward') or [] for r in gamedata.table('activity/player_return/return_sign')
            if r.get('ActId') == aid}

def open_acts(now=None):
    now = now or clock.now()
    out = []
    for r in gamedata.table('activity/activities'):
        if r.get('Class') == 'player_return' and _conf(r.get('Id')):
            a, b = clock.parse(r.get('StartTime')), clock.parse(r.get('EndTime'))
            if a and b and a <= now < b:
                out.append(r['Id'])
    return out

def quest_ids():
    """The mission quests of the open return activities (activity quests, group 7)."""
    out = set()
    for aid in open_acts():
        for stage in (_reward_conf(aid) or {}).get('AchieveId') or []:
            out |= {int(i) for i in stage}
    return out

def counted_ids():
    from . import quests
    q = quests._quest()
    return {i for i in quest_ids() if (q.get(i) or {}).get('Type') == T_SUBQUESTS}

def _sid(aid, pos):
    return int(aid) * 10 + pos + 2

def _get(ctx, aid, pos):
    return ctx.account.get_attr(50, _sid(aid, pos))

def _set(ctx, aid, pos, v):
    v = int(v) & 0xffffffff
    if _get(ctx, aid, pos) != v:
        ctx.account.set_attr(50, _sid(aid, pos), v); ctx.sync.attr(50, _sid(aid, pos), v); ctx.dirty = True

def _pset(ctx, sid, v):
    v = int(v) & 0xffffffff
    if ctx.account.get_attr(G_PLAYER, sid) != v:
        ctx.account.set_attr(G_PLAYER, sid, v); ctx.sync.attr(G_PLAYER, sid, v); ctx.dirty = True

def _today(now):
    return (now - 4 * 3600 + clock.ZONE) // DAY

def running(ctx, now=None):
    now = now or clock.now()
    aid = ctx.account.get_attr(G_PLAYER, S_ACT)
    conf = _conf(aid) if aid else None
    if not conf:
        return 0
    start = _get(ctx, aid, D_START)
    end = start + (int(conf.get('ActiveDay') or 14) + _get(ctx, aid, D_PROTECT)) * DAY
    return aid if start and start <= now < end else 0

def on_login(ctx, previous_login=None, now=None):
    """Count a sign-in day of a running return event, or start one when the account was away long enough."""
    now = now or clock.now()
    aid = running(ctx, now)
    if aid:
        if _get(ctx, aid, D_SIGNDAY) != _today(now):
            v = _get(ctx, aid, D_SIGN)
            days = min(0xff, (v & 0xff) + 1)
            _set(ctx, aid, D_SIGN, (v & 0xff00) | days); _set(ctx, aid, D_SIGNDAY, _today(now))
        return aid
    prev = int(previous_login if previous_login is not None else ctx.account.p.get('LastLoginTime') or 0)
    acts = open_acts(now)
    if not prev or not acts:
        return 0
    aid = acts[-1]
    conf = _conf(aid)
    last = ctx.account.get_attr(G_PLAYER, S_LAST)
    away = int(conf.get('FirstOfflineDay') or 14) if not last else int(conf.get('OfflineDay') or 28)
    if now - prev < away * DAY or (last and now - last < int(conf.get('IntervalDay') or 42) * DAY):
        return 0
    _pset(ctx, S_ACT, aid); _pset(ctx, S_LAST, now)
    _set(ctx, aid, D_START, now); _set(ctx, aid, D_SIGN, 1); _set(ctx, aid, D_LEVEL, int(ctx.account.p.get('Level') or 1))
    _set(ctx, aid, D_FIRST, 0); _set(ctx, aid, D_PROTECT, 0); _set(ctx, aid, D_SIGNDAY, _today(now))
    from . import quests
    for stage in (_reward_conf(aid) or {}).get('AchieveId') or []:
        for i in stage:
            quests._put(ctx, quests.G_QUEST, int(i), 0, False)
    return aid

def _pay(ctx, items):
    got = []
    for x in items or []:
        if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4]):
            got.append(x[:5])
    return got

def _stage(ctx, aid, now=None):
    start = _get(ctx, aid, D_START)
    return -(-((now or clock.now()) - start) // DAY) + 1

def _subquests(ctx, aid):
    from . import quests
    q = quests._quest()
    for stage in (_reward_conf(aid) or {}).get('AchieveId') or []:
        for i in stage:
            r = q.get(int(i)) or {}
            if r.get('Type') == T_SUBQUESTS:
                n = sum(1 for s in r.get('Param') or [] if quests.get(ctx.account, quests.G_QUEST, int(s))[1])
                p, c = quests.get(ctx.account, quests.G_QUEST, int(i))
                if not c and n != p:
                    quests._put(ctx, quests.G_QUEST, int(i), n, False)

@rpc('PlayerReturn_GetReward')
def get_reward(ctx, a):
    a = a or {}
    aid = running(ctx)
    if not aid or int(a.get('nId') or aid) != aid:
        return {'sErr': 'tip.not_open'}
    kind, got, days_got = int(a.get('nType') or 0), [], []
    if kind == 1:
        if _get(ctx, aid, D_FIRST):
            return {'sErr': 'tip.star_award_geted'}
        got = _pay(ctx, (_reward_conf(aid) or {}).get('FirstReward'))
        _set(ctx, aid, D_FIRST, 1)
    elif kind == 2:
        v = _get(ctx, aid, D_SIGN)
        signed, claimed = v & 0xff, v >> 8 & 0xff
        days = _sign_conf(aid)
        top = min(signed, max(days or [0]))
        for d in range(claimed + 1, top + 1):
            got += _pay(ctx, days.get(d)); days_got.append(d)
        _set(ctx, aid, D_SIGN, (max(claimed, top) << 8) | signed)
    elif kind == 3:
        from . import quests
        q = quests._quest()
        stages = (_reward_conf(aid) or {}).get('AchieveId') or []
        upto = _stage(ctx, aid)
        _subquests(ctx, aid)
        ids = [int(i) for n, s in enumerate(stages, 1) if n <= upto for i in s]
        if not a.get('bQuick'):
            ids = [i for i in ids if i == int(a.get('missionId') or 0)]
        for _ in range(2):
            for i in ids:
                if i in q:
                    got += quests._claim(ctx, quests.G_QUEST, i, q[i]) or []
            _subquests(ctx, aid)
            if not a.get('bQuick'):
                break
    return {'nId': aid, 'nType': kind, 'bShowReward': bool(got), 'tbRewards': got, 'tbSignDay': days_got}
