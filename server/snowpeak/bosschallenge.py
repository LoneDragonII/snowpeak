"""Boss Challenge (the permanent boss mode of the Challenge menu; its periods ended in 2023): client Challenge/Boss/Boss.lua, string attributes of group 50.

str sid 0 = open period (challenge/boss/boss_challenge), 1..100 = score reward claimed ('1', sid = boss_award ID),
101 = highest difficulty unlocked, and per boss (boss.txt ID): 10*id + 100 + {1,2,3} team members, +4 best score,
+5 finish time of that run, +6 clears this period, +7 tries this period. Total score = the sum of every boss's best.
Run score = the difficulty's base score (boss.txt BossLevel [difficulty, level, multiplier, score]) + the chosen
entries' scores (challenge/boss/entries Score). A new period starts with fresh records.
"""
import json, random
from . import clock, gamedata, rewards
from .handlers import rpc
from .features import open_row

GID, S_PERIOD, S_DIFF, BASE, SUB = 50, 0, 101, 100, 10

def _get(ctx, sid):
    try:
        return int(float(ctx.account.get_str_attr(GID, sid) or 0))
    except ValueError:
        return 0

def _set(ctx, sid, v):
    v = str(v)
    ctx.account.set_str_attr(GID, sid, v); ctx.sync.str_attr(GID, sid, v); ctx.dirty = True

def _boss_ids(row):
    return [int(row[k]) for k in sorted(row) if k.startswith('Boss') and k[4:].isdigit() and row.get(k)]

def ensure_period(ctx):
    row = open_row('challenge/boss/boss_challenge', 'StartTime', 'EndTime')
    if not row:
        return None
    if _get(ctx, S_PERIOD) != row['ID']:
        for sid in [int(k) & 0xffff for k in ctx.account.p.get('StrAttrs', {}) if int(k) >> 16 == GID]:
            if sid not in (S_PERIOD, S_DIFF) and ctx.account.get_str_attr(GID, sid):
                _set(ctx, sid, '')
        _set(ctx, S_PERIOD, row['ID'])
    return row

def total(ctx, row):
    return sum(_get(ctx, SUB * b + BASE + 4) for b in _boss_ids(row))

@rpc('BossLogic_GetOpenID')
def get_open_id(ctx, a):
    row = ensure_period(ctx)
    return {'nID': row['ID']} if row else {}

@rpc('BossLogic_EnterLevel')
def enter_level(ctx, a):
    a = a or {}
    ensure_period(ctx)
    seed = random.randint(1, 99999)
    ctx.session['boss'] = {'id': int(a.get('nID') or 0), 'diff': int(a.get('nDifficulty') or 1),
                           'entries': [int(x) for x in a.get('tbEntrie') or []], 'seed': seed}
    return {'nSeed': seed}

def _score(boss_id, diff, entries):
    boss = gamedata.by_id('challenge/boss/boss').get(boss_id) or {}
    base = next((int(l[3]) for l in boss.get('BossLevel') or [] if isinstance(l, list) and len(l) > 3 and l[0] == diff), 0)
    ent = gamedata.by_id('challenge/boss/entries')
    return base + sum(int((ent.get(e) or {}).get('Score') or 0) for e in entries)

@rpc('BossLogic_LevelSettlement')
def settlement(ctx, a):
    a = a or {}
    ensure_period(ctx)
    run = ctx.session.pop('boss', None) or {}
    bid = int(a.get('nID') or run.get('id') or 0)
    diff = int(a.get('nDiff') or run.get('diff') or 1)
    entries = [int(x) for x in a.get('tbEntrie') or run.get('entries') or []]
    base = SUB * bid + BASE
    score = _score(bid, diff, entries)
    if score > _get(ctx, base + 4):
        _set(ctx, base + 4, score)
        if ctx.session.get('boss_time'):
            _set(ctx, base + 5, ctx.session['boss_time'])
    _set(ctx, base + 6, _get(ctx, base + 6) + 1)
    _set(ctx, base + 7, _get(ctx, base + 7) + 1)
    if diff + 1 > _get(ctx, S_DIFF):
        _set(ctx, S_DIFF, diff + 1)
    from . import quests
    quests.event(ctx, 14)
    return {}

@rpc('BossLogic_LevelFail')
def level_fail(ctx, a):
    run = ctx.session.pop('boss', None) or {}
    bid = int((a or {}).get('nID') or run.get('id') or 0)
    if bid:
        _set(ctx, SUB * bid + BASE + 7, _get(ctx, SUB * bid + BASE + 7) + 1)
    return {}

@rpc('BossLogic_Record')
def record(ctx, a):
    a = a or {}
    if a.get('nTime'):
        ctx.session['boss_time'] = int(a['nTime'])
    return {'bRecord': bool(a.get('bRecord'))}

@rpc('BossLogic_Reset')
def reset(ctx, a):
    bid = int((a or {}).get('nID') or 0)
    for k in range(1, 8):
        if ctx.account.get_str_attr(GID, SUB * bid + BASE + k):
            _set(ctx, SUB * bid + BASE + k, '')
    return {}

def _claim(ctx, mileage, row):
    cfg = gamedata.by_id('challenge/boss/boss_award').get(mileage)
    if not cfg or not 0 < mileage < BASE or _get(ctx, mileage) or total(ctx, row) < int(cfg.get('ScoreCount') or 0):
        return []
    got = []
    for x in cfg.get('ScoreAward') or []:
        if rewards.grant(ctx, x[:4], x[4]):
            got.append(x[:5])
    _set(ctx, mileage, 1)
    return got

@rpc('BossLogic_GetReward')
def get_reward(ctx, a):
    row = ensure_period(ctx)
    return {'tbAward': _claim(ctx, int((a or {}).get('Mileage') or 0), row) if row else []}

@rpc('BossLogic_OneClicReward')
def one_click(ctx, a):
    row = ensure_period(ctx)
    got = []
    for m in gamedata.by_id('challenge/boss/boss_award') if row else []:
        got += _claim(ctx, int(m), row)
    ctx.reply_api = 'BossLogic_GetReward'
    return {'tbAward': got}
