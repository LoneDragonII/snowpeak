"""Quests: daily tasks, weeklies, achievements, event missions and battle pass missions, with real-clock resets.

Client side (Script/Achievement/*.lua): a quest's state is one attribute, value = progress << 1 | claimed bit.
  group 2   achievement/achievement   Group 1 daily tasks (give daily points), 2 weekly, 3 achievements, 4/5 branch
  group 7   achievement/activity_quest   activity quests; the battle pass missions are listed in battlepass/timelist
  group 14  dlc/dlc_mission (MissionID)   event missions; RefreshRule 1 = daily, 2 = weekly
  group 8   daily points: sid 1 = points today, sids 10.. = point rewards claimed (achievement/point_reward)
Days and weeks start at 04:00 local time (client GetTimeFor4AM); weeks on Monday.

Progress the server can see is counted (TRACKED: stage clears, operations, stamina spent, named items obtained or
used (item_event), quests whose Param quests are all claimed (type 62), shop purchases, echoes,
logins, adjutant level, daily point claims). Quest types it cannot see (minigames, co-op, upgrades not handled yet...)
are shown as done for daily/weekly tasks, active event missions and the season's pass missions (config.py
quest_untracked_complete, default on), so their rewards can be claimed; permanent achievements stay as they are.
Replaying an event (replay_reset, at login): the first login after an event was chosen (data/event.json event and
since differ from the last ones seen for this player, server_state.json "event_replay") clears the claims of the
event's one-time missions (event missions, activity quests the event pak opened from that day, not pass missions)
and the hub boss's damage reward claims, so a save that played the event before (also on the official servers)
earns them again. Unclaimed progress stays.
"""
import datetime, json, os, time
from . import clock, config, gamedata, rewards
from .handlers import rpc

G_ACH, G_QUEST, G_DLC, G_POINT = 2, 7, 14, 8
SID_POINTS, SID_POINT_CLAIM = 1, 10
DAILY, WEEKLY = 1, 2
TRACKED = {1, 3, 4, 5, 8, 11, 14, 60, 62, 128, 146}
DATA = os.environ.get('SNOWPEAK_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))
STATE = os.path.join(DATA, 'server_state.json')

# ---------- quest rows ----------
def _ach():
    return {r['ID']: r for r in gamedata.table('achievement/achievement') if 'ID' in r}

def _quest():
    return {r['ID']: r for r in gamedata.table('achievement/activity_quest') if 'ID' in r}

def _dlc():
    return {r['MissionID']: r for r in gamedata.table('dlc/dlc_mission') if 'MissionID' in r}

def _in_time(row, now):
    a, b = clock.parse(row.get('StartTime')), clock.parse(row.get('EndTime'))
    return (not a or a <= now) and (not b or now < b)

def _dlc_groups_open(now):
    return {r['GroupID'] for r in gamedata.table('dlc/dlc_mission_time') if 'GroupID' in r and _in_time(r, now)}

def bp_lists():
    """(daily, weekly, normal) mission ids of the open battle pass season."""
    from . import battlepass
    row = battlepass.season() or {}
    return set(row.get('Daily') or []), set(row.get('Weekly') or []), set(row.get('Normal') or [])

def active(now=None):
    """[(group, id, row, refresh)] of quests that can show now; refresh = DAILY, WEEKLY or 0."""
    now = now or clock.now()
    out = []
    for i, r in _ach().items():
        if r.get('Group') in (1, 2, 3, 4, 5) and _in_time(r, now):
            out.append((G_ACH, i, r, {1: DAILY, 2: WEEKLY}.get(r.get('Group'), 0)))
    daily, weekly, normal = bp_lists()
    from . import aliendefense, dreamcard, farmwar, puzzle, seasonboss, sevenday
    boss_tasks = (seasonboss.task_ids() | puzzle.task_ids() | sevenday.quest_ids() | aliendefense.quest_ids()
                  | farmwar.quest_ids() | dreamcard.quest_ids())
    from . import rmol, rogue3d, worldboss
    from . import bosspvp
    boss_tasks |= worldboss.quest_ids() | rmol.quest_ids() | rogue3d.quest_ids() | bosspvp.quest_ids()
    from . import activities
    boss_tasks |= activities.quest_ids()                      # feature tasks without dates of their own
    from . import extramission
    boss_tasks |= extramission.quest_ids()
    from . import dlcrogue, playerreturn
    boss_tasks |= dlcrogue.quest_ids() | playerreturn.quest_ids()
    from . import chess, starwish
    star_daily = starwish.repeat_ids()
    c_daily, c_weekly, c_normal = chess.quest_lists()
    from . import bagrogue
    b_daily, b_weekly, b_normal = bagrogue.quest_lists()
    c_daily, c_weekly, c_normal = c_daily | b_daily, c_weekly | b_weekly, c_normal | b_normal
    for i, r in _quest().items():
        if i in star_daily or i in c_daily:
            out.append((G_QUEST, i, r, DAILY))
        elif i in c_weekly or i in c_normal:
            out.append((G_QUEST, i, r, WEEKLY if i in c_weekly else 0))
        elif i in boss_tasks:
            out.append((G_QUEST, i, r, 0))
        elif i in daily or i in weekly or i in normal:
            out.append((G_QUEST, i, r, DAILY if i in daily else WEEKLY if i in weekly else 0))
        elif r.get('StartTime') and _in_time(r, now):
            out.append((G_QUEST, i, r, r.get('RefreshRule') or 0))
    groups = _dlc_groups_open(now)
    for i, r in _dlc().items():
        if r.get('GroupID') in groups and _in_time(r, now):
            out.append((G_DLC, i, r, r.get('RefreshRule') or 0))
    return out

# ---------- state ----------
def get(acc, g, i):
    v = acc.get_attr(g, i)
    return v >> 1, v & 1

def _put(ctx, g, i, progress, claimed):
    v = (int(progress) << 1) | (1 if claimed else 0)
    if ctx.account.get_attr(g, i) != v:
        ctx.account.set_attr(g, i, v); ctx.sync.attr(g, i, v); ctx.dirty = True

def _check_value(r):
    return int(r.get('CheckValue') or 1)

def _list(v):
    return v if isinstance(v, list) else ([] if v is None else [v])

def _matches(r, key):
    """Does an event (type 128: (kind, id)) match the quest's Param?"""
    p = _list(r.get('Param'))
    if key is None or not p:
        return True
    if key[0] == 'lvl':                                     # type 2: clear level Param[0]
        return p[0] == key[1]
    if key[0] == 'mindiff':
        return int(p[0]) <= key[1]
    if key[0] == 'puz':                                     # puzzle quests: Param[0] = puzzle id
        return p[0] == key[1]
    if key[0] == 'puzphase':                                # Param = [puzzle id, phase]
        return p[:2] == [key[1], key[2]]
    kind, ident = key
    if p[0] != kind:
        return False
    ids = p[1] if len(p) > 1 and isinstance(p[1], list) else []
    return not ids or ident in ids or (kind == 12 and ident >= 1000)    # Snowpeak's own banners count for echoes

def event(ctx, qtype, n=1, key=None):
    """Something happened n times: progress every active, unclaimed quest of that type."""
    for g, i, r, _ in active():
        if r.get('Type') == qtype and _matches(r, key):
            p, c = get(ctx.account, g, i)
            if not c:
                _put(ctx, g, i, min(p + n, 2 ** 30), c)

T_ITEM_GAIN, T_ITEM_USE = 3, 5

def _item_params(qtype):
    """{gdpl} that any quest of this type (obtain / use an item) names (-1 = any), so other items skip the scan."""
    key = (qtype, id(gamedata.table('dlc/dlc_mission')), id(gamedata.table('achievement/activity_quest')))
    if _ITEM_PARAMS.get('key') != key:
        out = set()
        for rows in (_ach().values(), _quest().values(), _dlc().values()):
            for r in rows:
                if r.get('Type') == qtype and isinstance(r.get('Param'), list) and len(r['Param']) >= 4:
                    out.add(tuple(int(x) for x in r['Param'][:4]))
        _ITEM_PARAMS.update(key=key, params=out)
    return _ITEM_PARAMS['params']

_ITEM_PARAMS = {}

def _gdpl_match(want, g):
    return all(int(w) == -1 or int(w) == x for w, x in zip(want[:4], g))

def item_event(ctx, qtype, g, n):
    """An item was obtained (type 3) or used (type 5) n times: progress the active quests naming it."""
    g = tuple(int(x) for x in g[:4])
    if not any(_gdpl_match(q, g) for q in _item_params(qtype)):
        return
    for gq, i, r, _ in active():
        p0 = r.get('Param')
        if r.get('Type') == qtype and isinstance(p0, list) and len(p0) >= 4 and _gdpl_match(p0, g):
            p, c = get(ctx.account, gq, i)
            if not c:
                _put(ctx, gq, i, min(p + int(n), 2 ** 30), c)

def state(ctx, qtype, value):
    """A level-like value (e.g. adjutant level): progress = the highest value seen."""
    for g, i, r, _ in active():
        if r.get('Type') == qtype:
            p, c = get(ctx.account, g, i)
            if not c and value > p:
                _put(ctx, g, i, value, c)

def _auto_complete(ctx, new_day=False):
    """Quests of types the server can't count. Daily/weekly ones: done right away, so their rewards can be claimed.
    One-time ones (season-long pass missions, event missions): a few more done each new day
    (config.py quest_untracked_per_day), so a season's rewards come over time instead of all at once."""
    if not config.get('quest_untracked_complete'):
        return
    budget = int(config.get('quest_untracked_per_day')) if new_day else 0
    from . import bosspvp, puzzle, seasonboss, worldboss
    from . import dlcrogue, playerreturn
    counted = (seasonboss.task_ids() | puzzle.task_ids() | worldboss.quest_ids() | bosspvp.quest_ids()
               | dlcrogue.quest_ids() | playerreturn.counted_ids())
    from . import house_games
    counted |= house_games.quest_ids()
    for g, i, r, refresh in sorted(active(), key=lambda x: (x[0] != G_QUEST, x[1])):
        if r.get('Type') in TRACKED or (g == G_ACH and r.get('Group') not in (1, 2)) or (g == G_QUEST and i in counted):
            continue
        p, c = get(ctx.account, g, i)
        if c or p >= _check_value(r):
            continue
        if refresh in (DAILY, WEEKLY):
            _put(ctx, g, i, _check_value(r), c)
        elif budget > 0:
            _put(ctx, g, i, _check_value(r), c); budget -= 1

# ---------- resets (04:00 game time, clock.ZONE; weeks from Monday) ----------
def period_keys(now=None):
    t = clock.dt((now or clock.now()) - 4 * 3600)
    return t.date().toordinal(), t.date().toordinal() - t.weekday()

def _load_state():
    try:
        return json.load(open(STATE, encoding='utf-8'))
    except (OSError, ValueError):
        return {}

def _save_state(st):
    os.makedirs(DATA, exist_ok=True)
    tmp = STATE + '.tmp'
    json.dump(st, open(tmp, 'w', encoding='utf-8'), indent=1)
    os.replace(tmp, STATE)

def resets(ctx):
    """Reset daily/weekly quests when a new day/week started since the last time. Returns (new_day, new_week)."""
    pid = str(ctx.account.p.get('Pid'))
    st = _load_state(); me = st.setdefault(pid, {})
    day, week = period_keys()
    new_day, new_week = me.get('quest_day') != day, me.get('quest_week') != week
    if not (new_day or new_week):
        return False, False
    for g, i, r, refresh in active():
        if (refresh == DAILY and new_day) or (refresh == WEEKLY and new_week):
            _put(ctx, g, i, 0, False)
    if new_day:
        for sid in [SID_POINTS] + list(range(SID_POINT_CLAIM, SID_POINT_CLAIM + 10)):
            if ctx.account.get_attr(G_POINT, sid):
                ctx.account.set_attr(G_POINT, sid, 0); ctx.sync.attr(G_POINT, sid, 0)
        ctx.dirty = True
    for sid, on in ((4, new_day), (5, new_week)):            # battle pass daily / weekly task exp counters
        if on and ctx.account.get_attr(25, sid):
            ctx.account.set_attr(25, sid, 0); ctx.sync.attr(25, sid, 0); ctx.dirty = True
    me['quest_day'], me['quest_week'] = day, week
    _save_state(st)
    return new_day, new_week

def replay_reset(ctx):
    from . import events, onlineboss
    (eid, date), since = events.selection(), events.since()
    if not eid or date or not since:
        return 0
    pid = str(ctx.account.p.get('Pid'))
    st = _load_state(); me = st.setdefault(pid, {})
    if me.get('event_replay') == [eid, since]:
        return 0
    daily, weekly, normal = bp_lists()
    n = 0
    for g, i, r, refresh in active():
        if refresh or (g == G_QUEST and (i in daily | weekly | normal or (clock.parse(r.get('StartTime')) or 0) < since)):
            continue
        if g in (G_DLC, G_QUEST) and get(ctx.account, g, i)[1]:
            _put(ctx, g, i, 0, False); n += 1
    row = onlineboss.open_act()
    if row and (clock.parse(row.get('StartTime')) or 0) >= since:
        onlineboss.ensure(ctx)
        if ctx.account.get_attr(onlineboss.GID, onlineboss.S_AWARD):
            ctx.account.set_attr(onlineboss.GID, onlineboss.S_AWARD, 0); ctx.sync.attr(onlineboss.GID, onlineboss.S_AWARD, 0)
            ctx.dirty = True; n += 1
    me['event_replay'] = [eid, since]
    _save_state(st)
    return n

def on_login(ctx):
    replay_reset(ctx)
    new_day, _ = resets(ctx)
    if new_day:
        event(ctx, 11)                                   # logged in on another day
    state(ctx, 1, int(ctx.account.p.get('Level') or 1))
    for g, i, r, _ in active():
        if g == G_QUEST and r.get('Type') == T_SUBQUESTS and r.get('Param'):
            _parents(ctx, int(r['Param'][0]))
    _auto_complete(ctx, new_day)

# ---------- rewards ----------
def _rewards_of(r):
    rw = r.get('Rewards') or []
    return [rw] if rw and not isinstance(rw[0], list) else rw

def _claim(ctx, g, i, r):
    p, c = get(ctx.account, g, i)
    if c or p < _check_value(r):
        return None
    got = []
    for x in _rewards_of(r):
        if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4]):
            got.append(x[:5])
    _put(ctx, g, i, p, True)
    if g == G_QUEST:
        _parents(ctx, i)
    if g == G_ACH and r.get('AchievementPoint'):
        pts = ctx.account.get_attr(G_POINT, SID_POINTS) + int(r['AchievementPoint'])
        ctx.account.set_attr(G_POINT, SID_POINTS, pts); ctx.sync.attr(G_POINT, SID_POINTS, pts)
    return got

T_SUBQUESTS = 62

def _parents(ctx, i):
    """Activity quests of Type 62 ("finish all of these") count their Param quests that are claimed."""
    q = _quest()
    for pid, r in q.items():
        if r.get('Type') == T_SUBQUESTS and i in (r.get('Param') or []):
            n = sum(1 for s in r['Param'] if get(ctx.account, G_QUEST, int(s))[1])
            p, c = get(ctx.account, G_QUEST, pid)
            if not c and n != p:
                _put(ctx, G_QUEST, pid, n, False)

def _ids(a):
    a = a or {}
    return [int(x) for x in (a.get('tbIdList') or ([a['nId']] if a.get('nId') else []))]

def _claim_point(ctx, idx):
    rows = sorted((r for r in gamedata.table('achievement/point_reward') if r.get('Group') == 1),
                  key=lambda r: r.get('AchievementPoint') or 0)
    sid = SID_POINT_CLAIM + idx - 1
    if not (1 <= idx <= len(rows)) or ctx.account.get_attr(G_POINT, sid) or \
            ctx.account.get_attr(G_POINT, SID_POINTS) < (rows[idx - 1].get('AchievementPoint') or 0):
        return None
    got = []
    for x in rows[idx - 1].get('Rewards') or []:
        if rewards.grant(ctx, x[:4], x[4]):
            got.append(x[:5])
    ctx.account.set_attr(G_POINT, sid, 1); ctx.sync.attr(G_POINT, sid, 1); ctx.dirty = True
    if all(ctx.account.get_attr(G_POINT, SID_POINT_CLAIM + k) for k in range(len(rows))):
        event(ctx, 146)                                  # all of today's point rewards claimed
    return got

@rpc('Achievement_GetReward')
def achievement_get(ctx, a):
    resets(ctx)
    i = int((a or {}).get('nId') or 0)
    r = _ach().get(i)
    got = _claim(ctx, G_ACH, i, r) if r else None
    return {'tbRewards': got or []} if got is not None else {'sErr': 'achievement.NotFinished'}

@rpc('Achievement_QuickGetReward')
def achievement_quick(ctx, a):
    resets(ctx)
    ach, out = _ach(), []
    for i in _ids(a):
        got = _claim(ctx, G_ACH, i, ach[i]) if i in ach else None
        if got:
            out.append(got)
    for idx in (a or {}).get('tbPointList') or []:
        got = _claim_point(ctx, int(idx))
        if got:
            out.append(got)
    return {'tbRewards': out}

@rpc('AchievementPoint_GetReward')
def point_get(ctx, a):
    resets(ctx)
    got = _claim_point(ctx, int((a or {}).get('nIndex') or 0))
    return {'tbRewards': got or []}

@rpc('AchievementDLC_GetReward')
def dlc_get(ctx, a):
    resets(ctx)
    i = int((a or {}).get('nId') or 0)
    r = _dlc().get(i)
    got = _claim(ctx, G_DLC, i, r) if r else None
    return {'tbRewards': got or []}

@rpc('AchievementDLC_QuickGetReward')
def dlc_quick(ctx, a):
    resets(ctx)
    dlc, out = _dlc(), []
    for i in _ids(a):
        got = _claim(ctx, G_DLC, i, dlc[i]) if i in dlc else None
        if got:
            out.append(got)
    return {'tbRewards': out}

def claim_quests(ctx, ids):
    """Activity quests (group 7), e.g. the battle pass missions: the rewards of every finished one, flattened."""
    resets(ctx)
    q, out = _quest(), []
    for i in ids:
        got = _claim(ctx, G_QUEST, int(i), q[int(i)]) if int(i) in q else None
        out += got or []
    return out

G_POP, POP_STEPS = 111, 2200
WEEKLY_DOT = range(200, 300)

def _list_ids(a):
    out = []
    for x in (a or {}).get('tbList') or []:
        try:
            out.append(int(x))
        except (TypeError, ValueError):
            pass
    return out

@rpc('AchievementExtend_WeeklyRedDot')
def weekly_red_dot(ctx, a):
    """A weekly task's unlock marker was seen: group 8 sid = task id (200-299) set to 1 (client Achievement_Extend.lua)."""
    for i in _list_ids(a):
        if i in WEEKLY_DOT and ctx.account.get_attr(G_POINT, i) != 1:
            ctx.account.set_attr(G_POINT, i, 1); ctx.sync.attr(G_POINT, i, 1); ctx.dirty = True
    return {}

@rpc('AchievementExtend_RefreshPopFlag')
def refresh_pop_flag(ctx, a):
    """Task completion pop-ups shown: bit id % 30 of group 111 sid id // 30 + 1, so each one shows once."""
    for i in _list_ids(a):
        sid = i // 30 + 1
        if i < 0 or sid > POP_STEPS:
            continue
        v = ctx.account.get_attr(G_POP, sid) | 1 << (i % 30)
        if ctx.account.get_attr(G_POP, sid) != v:
            ctx.account.set_attr(G_POP, sid, v); ctx.sync.attr(G_POP, sid, v); ctx.dirty = True
    return {}
