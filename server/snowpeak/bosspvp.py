"""Weekly Boss Challenge (the current one): client Challenge/BossPvp/BossPvp.lua, UMG/DungeonsBossNew.
Rotation (config boss_rotation): "random" (default) gives every week (Monday 04:00 game time to the next) one of the
past periods of challenge/bosspvp/boss_challenge (each with its own bosses and buffs; the 43-boss first season left
out), in a shuffled order per cycle through all of them, the same for every launch and never ending. The client
reads the period's dates from its own table, so BossPvpLogic_GetOpenID also sends tbTimeCfg (a list by period ID, the
client's GM sync): the week's period gets this week's dates and every other period none. "official" keeps the
table's dates (the last period ends in December 2026).
String attributes of group 51: 0 open period, 1 attempts left
today (challenge/bosspvp/num by weekday, refilled at 04:00), 3 day of the last refill (server only), 4 the week the
records belong to (server only), 10 + boss position
= highest difficulty ever cleared at that position (unlocks the skip button), per boss (boss.txt ID)
10 * id + 100 + {1,2,3} recorded team members (JSON), +4 best score, +5 its time, +6 clears this period, +7 tries this
period, +8 highest difficulty cleared this period. Difficulties below the last one cost an attempt.
Score = (difficulty base + per-second bonus * time left) * multiplier (boss.txt BossLevel [diff, level, mult, base,
per-second]). Tasks: tbTaskID, activity quests of type 158 (Param [boss position, difficulty]), reset each period.
Missions of type 48 (clear the Boss Challenge on difficulty Param[0] or higher) count every clear.
Ranking: offline the player is rank 1, so a week with a score pays pvpaward's rank-1 rewards when the next week starts."""
import json, random
from . import clock, config, gamedata
from .handlers import rpc
from .features import open_row

GID, S_PERIOD, S_NUM, S_DAY, S_WEEK, POS, BASE, SUB = 51, 0, 1, 3, 4, 10, 100, 10
WEEK, ANCHOR, MAX_BOSSES = 7 * 86400, '202301020400', 8
T_BOSS, T_CLEAR = 158, 48
SLOT_WEAPON, SLOTS_SUPPORT = 4, (1, 2, 3)

def _get(ctx, sid):
    try:
        return int(float(ctx.account.get_str_attr(GID, sid) or 0))
    except ValueError:
        return 0

def _set(ctx, sid, v):
    v = str(v) if v != '' else ''
    if (ctx.account.get_str_attr(GID, sid) or '') != v:
        ctx.account.set_str_attr(GID, sid, v); ctx.sync.str_attr(GID, sid, v); ctx.dirty = True

def boss_ids(row):
    out = []
    for i in range(1, 100):
        if not row.get(f'Boss{i}'):
            break
        out.append(int(row[f'Boss{i}']))
    return out

def boss(bid):
    return gamedata.by_id('challenge/bosspvp/boss').get(bid) or {}

def _today():
    from . import quests
    return quests.period_keys()[0] & 0x7fffffff

def _daily_num():
    t = clock.now() - 4 * 3600
    wd = clock.dt(t).isoweekday()
    return int(next((r.get('Num') for r in gamedata.table('challenge/bosspvp/num') if r.get('Week') == wd), 1) or 1)

def _random():
    return str(config.get('boss_rotation')).lower() != 'official'

def week(t=None):
    return int((clock.now() if t is None else t) - clock.parse(ANCHOR)) // WEEK

def week_window(w):
    a = clock.parse(ANCHOR) + w * WEEK
    return a, a + WEEK

def pool():
    return [r['ID'] for r in sorted(gamedata.table('challenge/bosspvp/boss_challenge'), key=lambda r: r['ID'])
            if 0 < len(boss_ids(r)) <= MAX_BOSSES and all(boss(b).get('BossLevel') for b in boss_ids(r))]

def _cycle(ids, c):
    order = list(ids)
    random.Random(f'snowpeak-bosspvp-{c}').shuffle(order)
    return order

def pick(w, ids=None):
    """The period ID of rotation week w: cycle w // len(ids) is a seeded shuffle of all periods; a cycle never starts
    with the period the previous cycle ended on."""
    ids = ids or pool()
    if not ids:
        return None
    n = len(ids)
    c, i = divmod(w, n)
    order = _cycle(ids, c)
    if n > 1 and order[0] == _cycle(ids, c - 1)[-1]:
        order[0], order[1] = order[1], order[0]
    return order[i]

def current():
    """(row, key, start, end) of the open period, or (None, ...)."""
    if not _random():
        row = open_row('challenge/bosspvp/boss_challenge', 'StartTime', 'EndTime')
        if not row:
            return None, 0, 0, 0
        return row, row['ID'], clock.parse(row.get('StartTime')), clock.parse(row.get('EndTime'))
    w = week()
    pid = pick(w)
    row = gamedata.by_id('challenge/bosspvp/boss_challenge').get(pid) if pid else None
    a, b = week_window(w)
    return (row, w, a, b) if row else (None, 0, 0, 0)

def time_cfg(row, a, b):
    n = max(r['ID'] for r in gamedata.table('challenge/bosspvp/boss_challenge'))
    return [{'nStartTime': a, 'nEndTime': b} if i == row['ID'] else {'nStartTime': 0, 'nEndTime': 0}
            for i in range(1, n + 1)]

def quest_ids():
    r = current()[0] or {}
    return {int(i) for i in r.get('tbTaskID') or []}

def _ranking_reward(ctx):
    """The week just over: a score in it earns the rank-1 row of challenge/bosspvp/pvpaward (offline there is no one
    else to rank against)."""
    scored = any(sid >= BASE and sid % SUB == 4 and _get(ctx, sid) > 0
                 for sid in [int(k) & 0xffff for k in ctx.account.p.get('StrAttrs', {}) if int(k) >> 16 == GID])
    if not scored:
        return []
    top = next((r for r in gamedata.table('challenge/bosspvp/pvpaward') if (r.get('Ranking') or [0, 0])[0] == 0), None)
    from . import rewards
    got = [x[:5] for x in (top or {}).get('Rewards') or [] if rewards.grant(ctx, x[:4], x[4])]
    ctx.session['bosspvp_rank_award'] = got
    return got

def rank_score(account):
    """The player's ranking score this period (the sum of each boss's best score) for the client's ranking queries
    (ReqRankList / ReqRank, gameserver.py): offline the player is the only entry, rank 1 once they have a score."""
    total = 0
    for k, v in account.p.get('StrAttrs', {}).items():
        gid, sid = int(k) >> 16, int(k) & 0xffff
        if gid == GID and sid >= BASE and sid % SUB == 4:
            try:
                total += int(float(v or 0))
            except ValueError:
                pass
    return total

def ensure(ctx):
    row, key, _, _ = current()
    if not row:
        return None
    if _get(ctx, S_PERIOD) != row['ID'] or _get(ctx, S_WEEK) != key:
        _ranking_reward(ctx)
        _set(ctx, S_WEEK, key)
        for sid in [int(k) & 0xffff for k in list(ctx.account.p.get('StrAttrs', {})) if int(k) >> 16 == GID]:
            if sid >= BASE:
                _set(ctx, sid, '')
        _set(ctx, S_PERIOD, row['ID'])
        from . import quests
        for q in row.get('tbTaskID') or []:
            if quests.get(ctx.account, quests.G_QUEST, int(q)) != (0, False):
                quests._put(ctx, quests.G_QUEST, int(q), 0, False)
    if _get(ctx, S_DAY) != _today():
        _set(ctx, S_DAY, _today()); _set(ctx, S_NUM, _daily_num())
    return row

def _diff_row(bid, diff):
    return next((l for l in boss(bid).get('BossLevel') or [] if isinstance(l, list) and l and l[0] == diff), None)

def _max_diff(bid):
    return len(boss(bid).get('BossLevel') or [])

def score(bid, diff, left):
    d = _diff_row(bid, diff)
    if not d:
        return 0
    n = (d[3] if len(d) > 3 else 0) + (d[4] * left if len(d) > 4 and left and left > 0 else 0)
    if len(d) > 2 and d[2]:
        n *= d[2]
    return int(n + 0.5)

def _position(row, bid):
    ids = boss_ids(row)
    return ids.index(bid) + 1 if bid in ids else 0

def _member(ctx, cid):
    acc = ctx.account
    from .growth import gdpl, enh
    card = acc.item(cid) if cid else None
    data = {'role': 0, 'weapon': 0, 's1': 0, 's2': 0, 's3': 0, 'wgdpl': [], 'wslot': [], 'sgdpl1': [], 'sgdpl2': [], 'sgdpl3': []}
    if not card:
        return data
    data['role'] = cid
    w = acc.item(acc.slot(card, SLOT_WEAPON))
    if w:
        e = enh(w)
        data['weapon'] = w['Id']
        data['wgdpl'] = list(gdpl(w)) + [int(e.get('Level') or 1), int(e.get('Evolue') or 0)]
        data['wslot'] = [int(v) for v in (w.get('Slots') or {}).values() if v]
    for j, s in enumerate(SLOTS_SUPPORT, 1):
        it = acc.item(acc.slot(card, s))
        if it:
            e = enh(it)
            data[f's{j}'] = it['Id']
            data[f'sgdpl{j}'] = list(gdpl(it)) + [int(e.get('Level') or 1), int(e.get('Break') or 0)]
    return data

def _team(ctx, tid):
    lu = next((x for x in ctx.account.p.get('Solutions') or [] if x.get('Index') == tid), {})
    return [int(lu.get(f'Member{i}') or 0) for i in (1, 2, 3)]

def _save_record(ctx, bid, pts, t, team):
    base = SUB * bid + BASE
    _set(ctx, base + 4, pts)
    _set(ctx, base + 5, t)
    for i, cid in enumerate(team[:3], 1):
        _set(ctx, base + i, json.dumps(_member(ctx, cid), separators=(',', ':')))

def _tasks(ctx, row):
    from . import quests
    q = {r['ID']: r for r in gamedata.table('achievement/activity_quest') if 'ID' in r}
    ids = boss_ids(row)
    for tid in row.get('tbTaskID') or []:
        t = q.get(int(tid))
        if not t or t.get('Type') != T_BOSS:
            continue
        pos, diff = (list(t.get('Param') or []) + [0, 0])[:2]
        bid = ids[pos - 1] if 0 < pos <= len(ids) else 0
        done = bid and _get(ctx, SUB * bid + BASE + 8) >= diff
        p, c = quests.get(ctx.account, quests.G_QUEST, int(tid))
        if done and not c and p < int(t.get('CheckValue') or 1):
            quests._put(ctx, quests.G_QUEST, int(tid), int(t.get('CheckValue') or 1), False)

def _cleared(ctx, row, bid, diff):
    base = SUB * bid + BASE
    if diff > _get(ctx, base + 8):
        _set(ctx, base + 8, diff)
    pos = _position(row, bid)
    if pos and diff > _get(ctx, POS + pos):
        _set(ctx, POS + pos, diff)
    _tasks(ctx, row)

@rpc('BossPvpLogic_GetOpenID')
def get_open_id(ctx, a):
    row = ensure(ctx)
    if not row:
        return {}
    if not _random():
        return {'nID': row['ID']}
    _, _, start, end = current()
    return {'nID': row['ID'], 'tbTimeCfg': time_cfg(row, start, end)}

@rpc('BossPvpLogic_EnterLevel')
def enter(ctx, a):
    a = a or {}
    row = ensure(ctx)
    bid, diff = int(a.get('nID') or 0), int(a.get('nDifficulty') or 1)
    if not row or bid not in boss_ids(row) or not _diff_row(bid, diff):
        return {'sErr': 'ui.TxtNotOpen'}
    if diff < _max_diff(bid) and _get(ctx, S_NUM) <= 0:
        return {'sErr': 'ui.TxtBossChallengeLimit'}
    seed = random.randint(1, 99999)
    ctx.session['bosspvp'] = {'id': bid, 'diff': diff, 'team': _team(ctx, int(a.get('nTeamID') or 0)), 'seed': seed}
    return {'nSeed': seed}

def _use_attempt(ctx, bid, diff):
    if diff < _max_diff(bid):
        _set(ctx, S_NUM, max(0, _get(ctx, S_NUM) - 1))

@rpc('BossPvpLogic_LevelSettlement')
def settle(ctx, a):
    a = a or {}
    row = ensure(ctx)
    run = ctx.session.pop('bosspvp', None) or {}
    bid = int(a.get('nID') or run.get('id') or 0)
    diff = int(a.get('nDiff') or run.get('diff') or 1)
    if not row or bid not in boss_ids(row):
        return {'Error': 'bossentries.BeOverdue'}
    base = SUB * bid + BASE
    pts = score(bid, diff, float(a.get('ResidueTime') or 0))
    t = int(float(a.get('nTime') or 0))
    team = run.get('team') or [0, 0, 0]
    if pts >= _get(ctx, base + 4):
        _save_record(ctx, bid, pts, t, team)
    else:
        ctx.session['bosspvp_last'] = {'id': bid, 'pts': pts, 'time': t, 'team': team}
    _set(ctx, base + 6, _get(ctx, base + 6) + 1)
    _set(ctx, base + 7, _get(ctx, base + 7) + 1)
    _use_attempt(ctx, bid, diff)
    _cleared(ctx, row, bid, diff)
    from . import quests
    quests.event(ctx, 14)
    quests.event(ctx, T_CLEAR, 1, ('mindiff', diff))
    return {'nScore': pts}

@rpc('BossPvpLogic_LevelFail')
def fail(ctx, a):
    a = a or {}
    row = ensure(ctx)
    run = ctx.session.pop('bosspvp', None) or {}
    bid = int(a.get('nID') or run.get('id') or 0)
    diff = int(a.get('nDiff') or run.get('diff') or 1)
    log = a.get('tbLog')
    reason = log.get('5') if isinstance(log, dict) else (log[4] if isinstance(log, list) and len(log) > 4 else None)
    if row and bid in boss_ids(row) and reason not in (2, 8, '2', '8'):
        _set(ctx, SUB * bid + BASE + 7, _get(ctx, SUB * bid + BASE + 7) + 1)
        _use_attempt(ctx, bid, diff)
    return {}

@rpc('BossPvpLogic_Record')
def record(ctx, a):
    a = a or {}
    last = ctx.session.pop('bosspvp_last', None)
    if a.get('bRecord') and last and last['id'] == int(a.get('nID') or last['id']):
        _save_record(ctx, last['id'], last['pts'], last['time'], last['team'])
    return {'bRecord': bool(a.get('bRecord'))}

@rpc('BossPvpLogic_LevelMopup')
def mopup(ctx, a):
    a = a or {}
    row = ensure(ctx)
    bid, diff = int(a.get('nID') or 0), int(a.get('nDiff') or 0)
    pos = _position(row or {}, bid)
    if not row or not pos or not 0 < diff < _get(ctx, POS + pos):
        return {}
    _cleared(ctx, row, bid, max(diff, min(_get(ctx, POS + pos), _max_diff(bid) - 1)))
    return {}

@rpc('BossPvpLogic_GetReward')
def get_reward(ctx, a):
    from . import quests
    row = ensure(ctx)
    ids, got = quest_ids(), []
    q = {r['ID']: r for r in gamedata.table('achievement/activity_quest') if 'ID' in r}
    if row:
        _tasks(ctx, row)
    for i in (a or {}).get('tbTaskID') or []:
        if int(i) in q and int(i) in ids:
            got += quests._claim(ctx, quests.G_QUEST, int(i), q[int(i)]) or []
    return {'tbAward': got}
