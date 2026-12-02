"""Rogue3D score-challenge seasons (server_10_season Type 3; client DLC/Rogue3D/Rogue3DScoreModel.lua, UMG/Rogue25).
Attribute group 124: 2401 + battle - 1 best score of a score battle, 2421 + battle - 1 score rewards taken (bit = reward
ID % 30; the battle's ScoreList picks its score_reward rows), 2441 + id // 30 buff unlocked (bit id % 30, score_buff ID). String attributes 56/7-12 = buff plans
{tbPlayerBuff, tbCommonBuff} as the client sends them.
Buff battles (materialbuff_battle): each wave reached pays its materialbuffdrop CoinReward, clearing every wave also the
battle's Coin; buffs carried out of the battle become unlocked; drone parts drop per wave (rogue3d_uav.py). Score battles (score_battle): the client keeps its
score to itself and sends the kills [[infinityPoint ID, count]] and the last boss [ID, damage in 1/10000]; the server
scores each kill at the average of that monster's wave-tier points (it does not know the wave of each kill).
Monster archive: 2501+ kills per monster_count ID (10 bits, 3 per value), 2801+ archive stars (3 bits, 10 per value),
3001 total stars, 2961+ star rewards taken (monster_riki_rewards); buff battles send the kills, each raising a
monster's star with the DropRandom chance of its current star for the kills so far."""
import json, random
from . import gamedata, rewards
from .handlers import rpc

GID, STR_GID = 124, 56
SCORE, AWARD, BUFF, PLAN = 2401, 2421, 2441, 7

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    v = int(v) & 0xffffffff
    if _get(ctx, sid) != v:
        ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v); ctx.dirty = True

def _t(name):
    return gamedata.table(f'dlc/rogue3d/score_model/{name}')

def _row(name, rid):
    return next((r for r in _t(name) if r.get('ID') == rid), None)

def buff_unlocked(ctx, bid):
    return _get(ctx, BUFF + bid // 30) >> (bid % 30) & 1

def unlock_buff(ctx, bid):
    if 0 < bid and BUFF + bid // 30 <= 2460:
        _set(ctx, BUFF + bid // 30, _get(ctx, BUFF + bid // 30) | 1 << (bid % 30))

def _grant(ctx, items, got):
    for x in items or []:
        if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4]):
            got.append(list(x[:5]))

def _point(pid):
    r = next((p for p in gamedata.table('dlc/rogue3d/infinityPoint') if p.get('ID') == pid), None)
    tiers = [t[1] for t in (r or {}).get('Point') or [] if isinstance(t, list) and len(t) > 1]
    return sum(tiers) / len(tiers) if tiers else 0

def score(kills, boss):
    n = sum(_point(int(k[0])) * int(k[1]) for k in kills or [] if isinstance(k, list) and len(k) > 1)
    if isinstance(boss, list) and len(boss) > 1:
        n += _point(int(boss[0])) * int(boss[1]) / 10000
    return int(n)

def _enter(ctx, a, kind):
    seed = random.randint(1, 99999)
    ctx.session['rogue3d_score'] = {'kind': kind, 'battle': int((a or {}).get('nBattleId') or 0), 'seed': seed}
    return {'nSeed': seed}

@rpc('Rogue3DScoreModel_EnterScoreLevel')
def enter_score(ctx, a):
    return _enter(ctx, a, 'score')

@rpc('Rogue3DScoreModel_EnterBuffLevel')
def enter_buff(ctx, a):
    return _enter(ctx, a, 'buff')

@rpc('Rogue3DScoreModel_BuffLevelSettlement')
def buff_settle(ctx, a):
    a = a or {}
    ctx.session.pop('rogue3d_score', None)
    bid, waves = int(a.get('nBattleId') or 0), max(0, int(a.get('nWaves') or 0))
    b, got = _row('materialbuff_battle', bid), []
    if not b:
        return {'tbAward': [], 'nWaves': waves}
    for d in _t('materialbuffdrop'):
        if d.get('MaterialBuffBattleID') == bid and int(d.get('Waves') or 0) <= waves:
            _grant(ctx, d.get('CoinReward'), got)
    if waves >= int(b.get('Waves') or 0):
        _grant(ctx, b.get('Coin'), got)
    for x in a.get('tbSaveBuff') or []:
        if _row('score_buff', int(x)):
            unlock_buff(ctx, int(x))
    from . import quests, rogue3d_uav
    quests.event(ctx, 14)
    return {'tbAward': got, 'nWaves': waves, 'tbMonsterDropRiki': monster_kills(ctx, a.get('tbKillMons')),
            'tbUavPart': rogue3d_uav.wave_drops(ctx, bid, waves)}

@rpc('Rogue3DScoreModel_ScoreLevelSettlement')
def score_settle(ctx, a):
    a = a or {}
    ctx.session.pop('rogue3d_score', None)
    bid = int(a.get('nBattleId') or 0)
    if not _row('score_battle', bid) or not 1 <= bid <= 10:
        return {'tbAward': [], 'nNewScore': 0, 'nOldScore': 0}
    old, new = _get(ctx, SCORE + bid - 1), score(a.get('tbMonsterList'), a.get('tbLastBoss'))
    if new > old:
        _set(ctx, SCORE + bid - 1, new)
    from . import quests
    quests.event(ctx, 14)
    return {'tbAward': [], 'nNewScore': new, 'nOldScore': old, 'tbMonsterDropRiki': []}

@rpc('Rogue3DScoreModel_LevelScoreAward')
def score_award(ctx, a):
    a = a or {}
    bid = int(a.get('nLevelId') or 0)
    best, got, ids = _get(ctx, SCORE + bid - 1) if 1 <= bid <= 10 else 0, [], []
    lst = (_row('score_battle', bid) or {}).get('ScoreList') or bid
    for i in a.get('tbIdList') or []:
        r = next((x for x in _t('score_reward') if x.get('ScoreBattle') == lst and x.get('ID') == int(i)), None)
        sid, bit = AWARD + bid - 1, int(i) % 30
        if r and best >= int(r.get('TargetScore') or 0) and not _get(ctx, sid) >> bit & 1:
            _set(ctx, sid, _get(ctx, sid) | 1 << bit)
            _grant(ctx, r.get('Reward'), got)
            ids.append(int(i))
    return {'nLevelId': bid, 'tbIdList': ids, 'tbAward': got}

@rpc('Rogue3DScoreModel_BuyBuff')
def buy_buff(ctx, a):
    bid = int((a or {}).get('nBuffId') or 0)
    r = _row('score_buff', bid)
    if not r or buff_unlocked(ctx, bid):
        return {'nBuffId': bid}
    cost = r.get('UnlockCoin') or []
    if len(cost) > 1:
        sid = int(cost[0]) * 2 + 1
        have = ctx.account.get_attr(rewards.CURRENCY_GROUP, sid)
        if have < int(cost[1]):
            return {'nBuffId': bid, 'sErr': 'rogue3.massage_coinNotEnough'}
        ctx.account.set_attr(rewards.CURRENCY_GROUP, sid, have - int(cost[1])); ctx.sync.attr(rewards.CURRENCY_GROUP, sid, have - int(cost[1]))
    unlock_buff(ctx, bid)
    return {'nBuffId': bid}

@rpc('Rogue3DScoreModel_SaveBuffPlan')
def save_plan(ctx, a):
    a = a or {}
    i = int(a.get('nIndex') or 0)
    if 1 <= i <= 6:
        data = {k: a[k] for k in ('tbPlayerBuff', 'tbCommonBuff') if a.get(k)}
        s = json.dumps(data, separators=(',', ':'), ensure_ascii=False) if data else ''
        ctx.account.set_str_attr(STR_GID, PLAN + i - 1, s); ctx.sync.str_attr(STR_GID, PLAN + i - 1, s); ctx.dirty = True
    return {'nIndex': i}

KILLS, RIKI, RIKI_AWARD, RIKI_TOTAL = 2501, 2801, 2961, 3001

def _bits(ctx, base, n_id, width):
    per = 32 // width
    sid = base + -(-n_id // per) - 1
    pos = ((n_id % per) + 1) * width - (width - 1)
    return sid, pos, (1 << width) - 1

def _read(ctx, base, n_id, width):
    sid, pos, mask = _bits(ctx, base, n_id, width)
    return _get(ctx, sid) >> pos & mask

def _write(ctx, base, n_id, width, v):
    sid, pos, mask = _bits(ctx, base, n_id, width)
    _set(ctx, sid, _get(ctx, sid) & ~(mask << pos) | (min(int(v), mask) & mask) << pos)

def monster_kills(ctx, kills):
    rows = {r['ID']: r for r in gamedata.table('dlc/rogue3d/monster_count') if r.get('ID')}
    new = []
    for k in kills or []:
        if not isinstance(k, list) or len(k) < 2 or int(k[0]) not in rows:
            continue
        mid, n = int(k[0]), int(k[1])
        total = _read(ctx, KILLS, mid, 10) + n
        _write(ctx, KILLS, mid, 10, total)
        r, star = rows[mid], _read(ctx, RIKI, mid, 3)
        tiers = r.get('DropRandom') or []
        if star < int(r.get('RikiMaxCount') or 0) and star < len(tiers):
            chance = next((int(t[1]) for t in tiers[star] if total >= int(t[0])), 0)
            if random.randint(1, 10000) <= chance:
                _write(ctx, RIKI, mid, 3, star + 1)
                _set(ctx, RIKI_TOTAL, _get(ctx, RIKI_TOTAL) + 1)
                new.append(mid)
    return new

@rpc('Rogue3D_MonsterRikiAward')
def monster_riki_award(ctx, a):
    ids = [int(x) for x in a] if isinstance(a, list) else [int(x) for x in (a or {}).get('tbIdList') or []]
    rows, got, done = {r['ID']: r for r in gamedata.table('dlc/rogue3d/monster_riki_rewards') if r.get('ID')}, [], []
    for i in ids:
        sid, bit = RIKI_AWARD + -(-i // 32), i % 32
        r = rows.get(i)
        if r and _get(ctx, RIKI_TOTAL) >= int(r.get('RikiCount') or 0) and not _get(ctx, sid) >> bit & 1:
            _set(ctx, sid, _get(ctx, sid) | 1 << bit)
            _grant(ctx, r.get('Rewards'), got)
            done.append(i)
    return {'tbIdList': done, 'tbAward': got}
