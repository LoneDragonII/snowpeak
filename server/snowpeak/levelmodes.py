"""Stage modes that settle like story stages (handlers.chapter_settle with their own level table):
character stories (Role, challenge/role), Repression (dlc/Repression), tower events (challenge/tower_event),
Fun Timed (fun_timed), the challenge tower levels (challenge/climbtower).

Repression (Launch/Repression/Repression_Chapter.lua, attribute group 31): 3 total score, 100 + (difficulty - 1) * 10
+ chapter - 1 the chapter's best boss score, 200 + ((difficulty - 1) * 10 + chapter - 1) * 15 + member * 5 + k its
recorded team (card, weapon, 3 support items), 11/12/13..27 the last boss run (level, score, team) shown on the
settlement screen. A boss level's Score is {{type, {threshold, score}...}...} per condition (1 time left as a share
of the countdown, 2 kills, 3 average health share, 4 damage, 5 passes): each condition gives the score of the highest
threshold reached, and they add up. Repression_Chapter_LevelScoreSelect {nType} keeps the run as the new record (the
total score grows by the difference); Repression_Chapter_ResetLevel clears a chapter's record."""
import json
from . import gamedata, rewards
from .handlers import rpc, chapter_settle, _new_seed, GID_LEVEL, GID_PASS

ROLE_GID, ROLE_COUNT, ROLE_DAY, ROLE_CASH = 9, 10000, 9999, 7
REP_GID, REP_AWARD, REP_SCORE, REP_CASH = 31, 2, 3, 12
REP_TMP_LEVEL, REP_TMP_SCORE, REP_TMP_TEAM, REP_BEST, REP_TEAM = 11, 12, 13, 100, 200

def _table(name):
    rows = gamedata.by_id(name)
    return lambda lid: rows.get(int(lid or 0))

def _enter(ctx, a, kind, look):
    a = a or {}
    lv = look(a.get('nID'))
    if not lv:
        return None
    mult = max(1, int(a.get('nMultiple') or 1))
    cost = sum((lv.get('ConsumeVigor') or [0, 0])[:2]) * mult
    if rewards.vigor(ctx) < cost:
        return {'sErr': 'error.vigor_not_enough'}
    seed = _new_seed()
    ctx.session['level'] = {'kind': kind, 'id': lv['ID'], 'seed': seed, 'mult': mult, 'team': a.get('nTeamID')}
    return {'nSeed': seed}

def _fail(ctx, a):
    ctx.session.pop('level', None)
    return {}

def _settle(ctx, a, look, after=None):
    a = a or {}
    pending = ctx.session.pop('level', None)
    lv = look(a.get('nID'))
    first = bool(lv) and ctx.account.get_attr(GID_PASS, lv['ID']) == 0
    out = chapter_settle(ctx, a, pending, look)
    if lv and pending and after:
        after(ctx, a, lv, pending, first)
    from . import quests
    quests.event(ctx, 2, 1, ('lvl', int(a.get('nID') or 0)))
    return out

# ---------- character stories ----------
ROLE = _table('challenge/role/level')

def _today():
    from . import quests
    return quests.period_keys()[0] & 0xffffffff

def role_daily(ctx):
    acc = ctx.account
    if acc.get_attr(ROLE_GID, ROLE_DAY) == _today():
        return
    acc.set_attr(ROLE_GID, ROLE_DAY, _today())
    for k in [k for k in acc.p['Attrs'] if int(k) >> 16 == ROLE_GID and (int(k) & 0xffff) > ROLE_COUNT]:
        acc.set_attr(ROLE_GID, int(k) & 0xffff, 0); ctx.sync.attr(ROLE_GID, int(k) & 0xffff, 0)
    limit = next((int(r['Num']) for r in gamedata.table('challenge/role/chapter_role') if r.get('Num') and not r.get('ID')), 0)
    sid = ROLE_CASH * 2 + 1
    if acc.get_attr(rewards.CURRENCY_GROUP, sid) < limit:
        acc.set_attr(rewards.CURRENCY_GROUP, sid, limit); ctx.sync.attr(rewards.CURRENCY_GROUP, sid, limit)
    ctx.dirty = True

def _role_pay(ctx, lv, mult):
    acc, sid = ctx.account, ROLE_CASH * 2 + 1
    cost = int(lv.get('Consume') or 0) * mult
    acc.set_attr(rewards.CURRENCY_GROUP, sid, max(0, acc.get_attr(rewards.CURRENCY_GROUP, sid) - cost))
    ctx.sync.attr(rewards.CURRENCY_GROUP, sid, acc.get_attr(rewards.CURRENCY_GROUP, sid))
    n = acc.get_attr(ROLE_GID, ROLE_COUNT + lv['ID']) + mult
    acc.set_attr(ROLE_GID, ROLE_COUNT + lv['ID'], n); ctx.sync.attr(ROLE_GID, ROLE_COUNT + lv['ID'], n)

def _role_ok(ctx, lv, mult):
    have = ctx.account.get_attr(rewards.CURRENCY_GROUP, ROLE_CASH * 2 + 1)
    num = int(lv.get('Num') if lv.get('Num') is not None else -2)
    return have >= int(lv.get('Consume') or 0) * mult and (num < 0 or ctx.account.get_attr(ROLE_GID, ROLE_COUNT + lv['ID']) + mult <= num)

@rpc('Role_EnterLevel')
def role_enter(ctx, a):
    role_daily(ctx)
    lv = ROLE((a or {}).get('nID'))
    if lv and not _role_ok(ctx, lv, max(1, int((a or {}).get('nMultiple') or 1))):
        return {'sErr': 'role.limit_1'}
    return _enter(ctx, a, 'role', ROLE) or {'sErr': 'tip.not_open'}

@rpc('Role_LevelSettlement')
def role_settle(ctx, a):
    return _settle(ctx, a, ROLE, lambda ctx, a, lv, p, first: _role_pay(ctx, lv, p.get('mult', 1)))

@rpc('Role_LevelFail')
def role_fail(ctx, a):
    return _fail(ctx, a)

@rpc('Role_LevelMoppingUp')
def role_sweep(ctx, a):
    a = a or {}
    role_daily(ctx)
    lv, n = ROLE(a.get('nID')), max(1, int(a.get('nMultiple') or 1))
    if not lv or not ctx.account.get_attr(GID_PASS, lv['ID']) or not _role_ok(ctx, lv, n):
        return {'tbAward': []}
    out = chapter_settle(ctx, {'nID': lv['ID'], 'nStar': 0}, {'id': lv['ID'], 'mult': n}, ROLE)
    _role_pay(ctx, lv, n)
    return {'tbAward': out}

@rpc('Role_GetOPenTime')
def role_open(ctx, a):
    return {}

# ---------- Repression ----------
REP = _table('dlc/Repression/level')

def _rep_version():
    from . import clock
    now = clock.now()
    for r in gamedata.table('dlc/Repression/opentime'):
        t = r.get('OpenTime') or []
        if len(t) == 2 and clock.parse(f'[{t[0]}]') <= now < clock.parse(f'[{t[1]}]'):
            return int(r['AID'])
    return 0

def _rep_chapter(lid):
    for r in gamedata.table('dlc/Repression/chapter'):
        if lid in (r.get('Level') or []):
            return int(r.get('ID') or 0), int(r.get('Difficult') or 1)
    return 0, 0

def _rep_value(kind, a):
    if kind == 1:
        total = float(a.get('nTotalTime') or 0)
        return max(0.0, 1 - float(a.get('nTime') or 0) / total) if total > 0 else 0.0
    if kind == 2:
        k = a.get('tbKill') or {}
        return sum(float(v) for v in (k.values() if isinstance(k, dict) else k) if isinstance(v, (int, float)))
    if kind == 3:
        h = a.get('tbHP') or {}
        vals = [float(v) for v in (h.values() if isinstance(h, dict) else h) if isinstance(v, (int, float))]
        return sum(vals) / len(vals) if vals else 0.0
    if kind == 4:
        return float(a.get('nTotalDamage') or 0)
    if kind == 5:
        return float(a.get('nPassNum') or 0)
    return 0.0

def rep_boss_score(lv, a):
    total = 0
    for cond in lv.get('Score') or []:
        if not isinstance(cond, list) or not cond:
            continue
        v = _rep_value(int(cond[0]), a)
        total += max([int(s) for th, s in (x for x in cond[1:] if isinstance(x, list) and len(x) == 2) if v >= th] or [0])
    return total

def _rep_team(ctx, tid):
    acc = ctx.account
    lu = next((x for x in acc.p.get('Solutions') or [] if x.get('Index') == tid), {})
    out = []
    for i in (1, 2, 3):
        cid = int(lu.get(f'Member{i}') or 0)
        card = acc.item(cid) if cid else None
        row = [cid, 0, 0, 0, 0]
        if card:
            row[1] = acc.slot(card, 4) or 0
            for j, s in enumerate((1, 2, 3), 2):
                row[j] = acc.slot(card, s) or 0
        out.append(row)
    return out

def _rep_put(ctx, sid, v):
    v = int(v) & 0xffffffff
    if ctx.account.get_attr(REP_GID, sid) != v:
        ctx.account.set_attr(REP_GID, sid, v); ctx.sync.attr(REP_GID, sid, v); ctx.dirty = True

def _rep_slot(chapter, diff):
    return (diff - 1) * 10 + chapter - 1

def _rep_after(ctx, a, lv, pending, first):
    if int(lv.get('Type') or 0) == 1:
        score = rep_boss_score(lv, a)
        _rep_put(ctx, REP_TMP_LEVEL, lv['ID']); _rep_put(ctx, REP_TMP_SCORE, score)
        for i, row in enumerate(_rep_team(ctx, int(pending.get('team') or 0))):
            for k, v in enumerate(row):
                _rep_put(ctx, REP_TMP_TEAM + i * 5 + k, v)
        return
    if first:
        sc = int((lv.get('Score') or [0])[0])
        acc = ctx.account
        acc.set_attr(REP_GID, REP_SCORE, acc.get_attr(REP_GID, REP_SCORE) + sc); ctx.sync.attr(REP_GID, REP_SCORE, acc.get_attr(REP_GID, REP_SCORE))

@rpc('Repression_Chapter_EnterLevel')
def rep_enter(ctx, a):
    return _enter(ctx, a, 'repression', REP) or {'sErr': 'tip.not_open'}

@rpc('Repression_Chapter_LevelSettlement')
def rep_settle(ctx, a):
    return _settle(ctx, a, REP, _rep_after)

@rpc('Repression_Chapter_LevelFail')
def rep_fail(ctx, a):
    return _fail(ctx, a)

@rpc('Repression_Chapter_LevelScoreSelect')
def rep_score_select(ctx, a):
    acc = ctx.account
    lid = acc.get_attr(REP_GID, REP_TMP_LEVEL)
    chapter, diff = _rep_chapter(lid)
    if not (a or {}).get('nType') or not chapter:
        return {}
    best_sid = REP_BEST + _rep_slot(chapter, diff)
    new, old = acc.get_attr(REP_GID, REP_TMP_SCORE), acc.get_attr(REP_GID, best_sid)
    _rep_put(ctx, best_sid, new)
    _rep_put(ctx, REP_SCORE, max(0, acc.get_attr(REP_GID, REP_SCORE) + new - old))
    base = REP_TEAM + _rep_slot(chapter, diff) * 15
    for k in range(15):
        _rep_put(ctx, base + k, acc.get_attr(REP_GID, REP_TMP_TEAM + k))
    return {}

@rpc('Repression_Chapter_ResetLevel')
def rep_reset(ctx, a):
    a = a or {}
    chapter, diff = int(a.get('nChapterID') or 0), int(a.get('nDifficult') or 1)
    if not 0 < chapter <= 10 or not 0 < diff <= 10:
        return {}
    acc = ctx.account
    best_sid = REP_BEST + _rep_slot(chapter, diff)
    _rep_put(ctx, REP_SCORE, max(0, acc.get_attr(REP_GID, REP_SCORE) - acc.get_attr(REP_GID, best_sid)))
    _rep_put(ctx, best_sid, 0)
    base = REP_TEAM + _rep_slot(chapter, diff) * 15
    for k in range(15):
        _rep_put(ctx, base + k, 0)
    return {}

@rpc('Repression_Chapter_Difficult_Select')
def rep_diff_select(ctx, a):
    return {}

@rpc('Repression_ChangeFormation')
def rep_formation(ctx, a):
    """The team the client keeps as current (13..27): a trial card as [id, 0, 0, 0, 0], an own card with its weapon
    and support items, like a recorded team."""
    acc = ctx.account
    form = (a or {}).get('tbFormation') if isinstance(a, dict) else None
    for i in range(3):
        e = form[i] if isinstance(form, list) and i < len(form) and isinstance(form[i], list) else []
        cid = int(e[0]) if e and isinstance(e[0], (int, float)) else 0
        row = [cid, 0, 0, 0, 0]
        card = acc.item(cid) if cid and not (len(e) > 1 and e[1] is True) else None
        if card:
            row[1] = acc.slot(card, 4) or 0
            for j, sl in enumerate((1, 2, 3), 2):
                row[j] = acc.slot(card, sl) or 0
        for k, v in enumerate(row):
            _rep_put(ctx, REP_TMP_TEAM + i * 5 + k, v)
    return {}

@rpc('Repression_Chapter_STAR_AWARD')
def rep_award(ctx, a):
    rows = [r for r in gamedata.table('dlc/Repression/award') if r.get('Ver') == _rep_version()]
    acc, got = ctx.account, []
    have = acc.get_attr(REP_GID, REP_SCORE)
    for i in (a if isinstance(a, list) else []):
        i = int(i)
        if 0 < i <= len(rows) and have >= int(rows[i - 1].get('Score') or 0) and not acc.get_attr(REP_GID, REP_AWARD) >> i & 1:
            v = acc.get_attr(REP_GID, REP_AWARD) | 1 << i
            acc.set_attr(REP_GID, REP_AWARD, v); ctx.sync.attr(REP_GID, REP_AWARD, v); ctx.dirty = True
            got += [x[:5] for x in rows[i - 1].get('Award') or [] if rewards.grant(ctx, x[:4], x[4])]
    return got

# ---------- tower events and the challenge tower's levels ----------
TOWER_EVENT = _table('challenge/tower_event/level')
CLIMB = _table('challenge/climbtower/level')

@rpc('TowerEventChapter_EnterLevel')
def tower_event_enter(ctx, a):
    return _enter(ctx, a, 'towerevent', TOWER_EVENT) or {'sErr': 'tip.not_open'}

@rpc('TowerEventChapter_LevelSettlement')
def tower_event_settle(ctx, a):
    return _settle(ctx, a, TOWER_EVENT)

@rpc('TowerEventChapter_LevelFail')
def tower_event_fail(ctx, a):
    return _fail(ctx, a)

@rpc('TowerLevel_EnterLevel')
def climb_enter(ctx, a):
    return _enter(ctx, a, 'tower', CLIMB) or {'sErr': 'tip.not_open'}

@rpc('TowerLevel_LevelSettlement')
def climb_settle(ctx, a):
    out = _settle(ctx, a, CLIMB)
    from . import climbtowerlogic
    climbtowerlogic.on_clear(ctx, a or {})
    return out

@rpc('TowerLevel_LevelFail')
def climb_fail(ctx, a):
    from . import climbtowerlogic
    climbtowerlogic.on_fail(ctx, a or {})
    return _fail(ctx, a)

# ---------- Fun Timed (score stages: StarCondition {33, score}, StarAwards per star, first time each) ----------
FUN = _table('fun_timed/level')

@rpc('FunTimed_EnterLevel')
def fun_enter(ctx, a):
    return _enter(ctx, a, 'funtimed', FUN) or {'sErr': 'tip.not_open'}

@rpc('FunTimed_LevelExit')
def fun_exit(ctx, a):
    return _fail(ctx, a)

@rpc('FunTimed_LevelSettlement')
def fun_settle(ctx, a):
    a = a or {}
    ctx.session.pop('level', None)
    lv = FUN(a.get('nID'))
    if not lv:
        return []
    acc, lid, score = ctx.account, lv['ID'], int(a.get('nScore') or 0)
    old = acc.get_attr(GID_LEVEL, lid)
    stars = 0
    for i, c in enumerate(lv.get('StarCondition') or []):
        if isinstance(c, list) and len(c) >= 2 and score >= int(c[1]):
            stars |= 1 << i
    got = []
    for i, items in enumerate(lv.get('StarAwards') or []):
        if stars >> i & 1 and not old >> i & 1:
            got += [x[:5] for x in items if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4])]
    acc.set_attr(GID_LEVEL, lid, old | stars | 1 << 8); ctx.sync.attr(GID_LEVEL, lid, old | stars | 1 << 8)
    acc.set_attr(GID_PASS, lid, acc.get_attr(GID_PASS, lid) + 1); ctx.sync.attr(GID_PASS, lid, acc.get_attr(GID_PASS, lid))
    ctx.dirty = True
    from . import quests
    quests.event(ctx, 14)
    return [got, [], []]
