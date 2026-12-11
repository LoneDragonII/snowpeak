"""Dorm minigames (House_Request FuncNames, routed from house.py): massage, water gun, bar card game, drink
throwing, coin pusher. The client plays each game itself and sends the
result; the server keeps the attributes (group 101) the client reads, the games' achievements (activity quests,
group 7: progress << 1 | claimed) and grants rewards. Layouts per game below.

Massage (client House/HouseMassage.lua, tables house/massage/*): room level 10001 (exp within the level 10002,
massage_level_reward Exp to the next level, at most 15), level rewards claimed 10003 + L//30 bit L%30. Per girl from
11000 + girl*50: 1-20 the last ten results (time, stars | difficulty << 10 | evaluation << 20; 23 = next slot),
24 + difficulty max stars (bits 0-2) | plays << 3, 31 + difficulty stars earned, 38 five-star rewards claimed (bit
difficulty), 39 highest unlocked difficulty (0 = 1). A won massage adds massage_difficulty AddExp[stars]; five stars
on the highest difficulty unlocks the next (UnLockStar). Rewards of genre 16 (the room stamina shown on level rewards)
are display only: stamina follows the room level.

Water gun (hot spring; client House/HouseHotSpring.lua, tables house/LoveGun/*): 15011 level, 15012 exp within it,
15013 + L//30 bit L%30 level rewards claimed, 15016 best endless streak, 15017 + id//30 bit id%30 handbook items seen,
15019 guide done, 15100 + girl*10 + 1 the girl's story cleared (two of them open endless mode). Achievements: activity
quests (group 7) listed in WaterGunAchiev.

Bar card game (client House/HousePub.lua + GuessPoker*, tables house/GuessPoker/*): 16001 total exp (GuessPokerRewards
Exp per level, max 15), 16002/16003 level rewards claimed (bit L, levels 31+ bit L-30), 16004/16005 blind-box gallery
(bit = row of GuessPokerBlind), 16006 the game's seed. Records per kind k = (mode-1)*3 + players-1 at 16010 +
(k-1)*10: +1 games | wins << 16, +2 win streak | loss streak << 16, +3 best score, +4 average rank x100, +5 doubt %,
+6 doubted %, +7 cards per play x100, +8 true-drink %. Exp per game: GuessPokerMode RankExp[rank] (TrialExp with a
trial girl seated). Achievements: activity quests (group 7) in GuessPokerAchv; the client reports some
(PubGameAchievementFinish), the rest follow from the settlement.

Drink throwing (beach; client House/HouseMiniGame/HouseThrow, tables house/Throw/*): 17002 best challenge score, 17003
level, 17004 exp within it (ThrowAward), 17010 + i guides done, 17020 + L level reward claimed, 17050 + drink times
made, 17110/17140/17170 + girl star-quest counts (success / without the skill / the ordered drink). Exp (ThrowExp by
mode): DefExp + MakeExp per drink made (MakeOrderExp when ordered), +10% with the girl's card, +20% with her outfit.
The client sends a settlement after each girl of a challenge (bFinishGame false) and waits only for the last one.

Coin pusher (arcade; client House/HouseMiniGame/HouseArcade, tables house/coinpusher/*): 18002 total exp
(coinpusher_rewards Exp per level), 18003 level rewards claimed (bit L), 18004 best endless score, 18005 endless open
for girl (bit), 18010 + girl normal rounds (5 open her endless mode, ChallengeUnlock), 18036 + condition values (2 =
best solo round), 18056+ props used (type | id << 8 | count << 16, contiguous). Exp: rounds x TurnExp
(coinpusher_exp), +10% with the girl's card, +20% with her outfit.
"""
import random
from . import clock, gamedata
from .house import _get, _set, _int, _bits, _put_bits

def _grant_list(ctx, items):
    from . import rewards
    out = []
    for x in items or []:
        if isinstance(x, list) and len(x) >= 5:
            if int(x[0]) != 16:
                rewards.grant(ctx, x[:4], int(x[4]))
            out.append([int(v) for v in x[:5]])
    return out

M_ROOM, M_LEVEL, M_EXP, M_REWARD = 10000, 1, 2, 3
M_GIRL, M_HIST, M_NEXT, M_STARS, M_SUM, M_FIVE, M_UNLOCK = 11000, 1, 23, 24, 31, 38, 39

def _m_levels():
    return {int(r['Level']): r for r in gamedata.table('house/massage/massage_level_reward')}

def _m_girl(girl, off):
    return M_GIRL + girl * 50 + off

def massage_success(ctx, a):
    girl, hl, star = _int(a, 'GirlId'), _int(a, 'HardLevel'), max(0, min(5, _int(a, 'Star')))
    girls = {int(r['GirlId']) for r in gamedata.table('house/massage/massage_girls')}
    unlocked = max(1, _get(ctx, _m_girl(girl, M_UNLOCK))) if girl in girls else 0
    if not a.get('IsSuccess') or girl not in girls or not 1 <= hl <= min(3, unlocked):
        return {'IsSuccess': False}
    diff = next((r for r in gamedata.table('house/massage/massage_difficulty') if int(r['Difficulty']) == hl), {})
    add = list(diff.get('AddExp') or [])
    exp_gain = int(add[star - 1]) if 1 <= star <= len(add) else 0
    levels = _m_levels()
    level, exp = max(1, _get(ctx, M_ROOM + M_LEVEL)), _get(ctx, M_ROOM + M_EXP) + exp_gain
    while level < max(levels) and exp >= int(levels[level].get('Exp') or 10 ** 9):
        exp -= int(levels[level]['Exp']); level += 1
    _set(ctx, M_ROOM + M_LEVEL, level); _set(ctx, M_ROOM + M_EXP, exp)
    v = _get(ctx, _m_girl(girl, M_STARS + hl))
    _set(ctx, _m_girl(girl, M_STARS + hl), _put_bits(_put_bits(v, 0, 3, max(_bits(v, 0, 3), star)), 3, 28, _bits(v, 3, 28) + 1))
    _set(ctx, _m_girl(girl, M_SUM + hl), _get(ctx, _m_girl(girl, M_SUM + hl)) + star)
    evals = [r for r in gamedata.table('house/massage/massage_evaluate') if int(r.get('Girl') or 0) == girl]
    eva = random.randint(1, max(1, len(evals)))
    now = clock.now()
    slot = _get(ctx, _m_girl(girl, M_NEXT)) % 10
    used = {_get(ctx, _m_girl(girl, M_HIST + i * 2)) for i in range(10)}
    while now in used:
        now += 1
    _set(ctx, _m_girl(girl, M_HIST + slot * 2), now)
    _set(ctx, _m_girl(girl, M_HIST + slot * 2 + 1), star | hl << 10 | eva << 20)
    _set(ctx, _m_girl(girl, M_NEXT), (slot + 1) % 10)
    new = star >= int(diff.get('UnLockStar') or 5) and hl == unlocked and hl < 3
    if new:
        _set(ctx, _m_girl(girl, M_UNLOCK), hl + 1)
    return {'IsSuccess': True, 'HisTime': now, 'EvaRandId': eva, 'HasUnLockNewHardLevel': bool(new)}

def massage_level_reward(ctx, a):
    lv = _int(a, 'Level')
    row = _m_levels().get(lv)
    sid, bit = M_ROOM + M_REWARD + lv // 30, lv % 30
    if not row or lv < 2 or lv > max(1, _get(ctx, M_ROOM + M_LEVEL)) or _bits(_get(ctx, sid), bit, 1):
        return {'tbReward': []}
    _set(ctx, sid, _put_bits(_get(ctx, sid), bit, 1, 1))
    return {'tbReward': _grant_list(ctx, row.get('Item'))}

def massage_hard_reward(ctx, a):
    girl, hl = _int(a, 'GirlId'), _int(a, 'HardLevel')
    row = next((r for r in gamedata.table('house/massage/massage_girls') if int(r['GirlId']) == girl), None)
    sid = _m_girl(girl, M_FIVE)
    if not row or not 1 <= hl <= 3 or _bits(_get(ctx, _m_girl(girl, M_STARS + hl)), 0, 3) < 5 or _bits(_get(ctx, sid), hl, 1):
        return {'tbReward': []}
    _set(ctx, sid, _put_bits(_get(ctx, sid), hl, 1, 1))
    reward = row.get(f'Reward{hl}') or []
    return {'tbReward': _grant_list(ctx, [reward]) if reward else []}

ACTIONS = {
    'MassageSuccess': massage_success, 'GetMassageLevelReward': massage_level_reward,
    'GetGirlMassageHardLevelReward': massage_hard_reward,
}

ACH_GID = 7

def _quest_row(qid):
    return gamedata.by_id('achievement/activity_quest', 'ID').get(int(qid))

def _ach_progress(ctx, qid, value, add=False):
    from . import quests
    p, c = quests.get(ctx.account, ACH_GID, qid)
    v = p + int(value) if add else max(p, int(value))
    if v != p:
        quests._put(ctx, ACH_GID, qid, v, c)

def _ach_done(ctx, qid):
    row = _quest_row(qid)
    if row:
        _ach_progress(ctx, qid, int(row.get('CheckValue') or 1))

def _ach_claim(ctx, qid):
    from . import quests
    row = _quest_row(qid)
    return quests._claim(ctx, ACH_GID, int(qid), row) if row else None

def _ach_ids(table):
    return [int(r['ID']) for r in gamedata.table(table)]

def _ach_of_type(table, ach_type, param=None):
    out = []
    for qid in _ach_ids(table):
        row = _quest_row(qid) or {}
        if int(row.get('Type') or 0) == ach_type and (param is None or list(row.get('Param') or [])[:1] == [param]):
            out.append(qid)
    return out

def _level_up(ctx, level_sid, exp_sid, gain, rows):
    need = {int(r['Level']): int(r.get('Exp') or 0) for r in rows}
    top = max(need) if need else 1
    level, exp = max(1, _get(ctx, level_sid)), _get(ctx, exp_sid) + int(gain)
    while level < top and need.get(level) and exp >= need[level]:
        exp -= need[level]; level += 1
    _set(ctx, level_sid, level); _set(ctx, exp_sid, exp)

W, W_LEVEL, W_EXP, W_REWARD, W_BEST, W_ITEMS, W_GUIDE, W_GIRL = 15000, 11, 12, 13, 16, 17, 19, 100
W_ACH = 'house/LoveGun/WaterGunAchiev'

def _w_mode(mode):
    return next((r for r in gamedata.table('house/LoveGun/ModeInfo') if int(r['ModeType']) == mode), {})

def roulette_end(ctx, a):
    mode, girl, result = _int(a, 'ModeType'), _int(a, 'GirlId'), _int(a, 'IsSuccess')
    if result not in (0, 1) or mode not in (1, 2):
        return {'IsSuccess': result}
    state = a.get('RoundsState') or {}
    won = [state.get(str(k), state.get(k)) if isinstance(state, dict) else (state[k - 1] if k <= len(state) else 0)
           for k in (1, 2, 3)]
    per = list(_w_mode(mode).get('ExpForMiniRound') or [])
    gain = sum(int(per[k]) for k in range(min(3, len(per))) if int(won[k] or 0) == 1)
    _level_up(ctx, W + W_LEVEL, W + W_EXP, gain, gamedata.table('house/LoveGun/WaterGunRewards'))
    row = _w_mode(mode)
    money = min(int(row.get('BaseMoney') or 6666) * 2 ** max(0, _int(a, 'Rounds') - 1), int(row.get('MaxMoney') or 999999999))
    if result == 0 and mode == 1 and girl:
        _set(ctx, W + W_GIRL + girl * 10 + 1, 1)
        if girl == 5:
            _set(ctx, W + W_GUIDE, 1)
        for q in _ach_of_type(W_ACH, 264, girl):
            _ach_done(ctx, q)
    elif result == 0 and mode == 2:
        if _int(a, 'Rounds') > _get(ctx, W + W_BEST):
            _set(ctx, W + W_BEST, _int(a, 'Rounds'))
        for q in _ach_of_type(W_ACH, 267):
            _ach_progress(ctx, q, money)
    if result == 1:
        for q in _ach_of_type(W_ACH, 265, mode):
            _ach_done(ctx, q)
        if mode == 2:
            for q in _ach_of_type(W_ACH, 268):
                _ach_progress(ctx, q, money, add=True)
    return {'IsSuccess': result}

def watergun_items(ctx, a):
    for i in a.get('tbItem') or []:
        try:
            i = int(i)
        except (TypeError, ValueError):
            continue
        if 0 <= i <= 59:
            sid = W + W_ITEMS + i // 30
            _set(ctx, sid, _put_bits(_get(ctx, sid), i % 30, 1, 1))
    seen = lambda lo, hi: sum(_bits(_get(ctx, W + W_ITEMS + i // 30), i % 30, 1) for i in range(lo, hi + 1))
    for q in _ach_of_type(W_ACH, 270):
        _ach_progress(ctx, q, seen(1, 8))
    for q in _ach_of_type(W_ACH, 276):
        _ach_progress(ctx, q, seen(9, 14))
    return {}

def watergun_achievement(ctx, a):
    t = _int(a, 'AchType')
    for r in gamedata.table(W_ACH):
        if int(r.get('AchType') or 0) == t:
            _ach_done(ctx, int(r['ID']))
    return {}

def _level_rewards(ctx, base, level_sid, rows, levels):
    level, got = max(1, _get(ctx, level_sid)), []
    rows = {int(r['Level']): r for r in rows}
    for lv in levels:
        sid, bit = base + lv // 30, lv % 30
        if lv not in rows or lv > level or _bits(_get(ctx, sid), bit, 1):
            continue
        _set(ctx, sid, _put_bits(_get(ctx, sid), bit, 1, 1))
        got += _grant_list(ctx, [rows[lv].get('Reward')])
    return got

def watergun_level_reward(ctx, a):
    return {'tbReward': _level_rewards(ctx, W + W_REWARD, W + W_LEVEL, gamedata.table('house/LoveGun/WaterGunRewards'), [_int(a, 'Level')])}

def watergun_all_level_rewards(ctx, a):
    rows = gamedata.table('house/LoveGun/WaterGunRewards')
    return {'tbReward': _level_rewards(ctx, W + W_REWARD, W + W_LEVEL, rows, [int(r['Level']) for r in rows])}

def watergun_ach_reward(ctx, a):
    qid = _int(a, 'AchId')
    if qid in _ach_ids(W_ACH):
        _ach_claim(ctx, qid)
    return {'AchId': qid}

def watergun_all_ach_rewards(ctx, a):
    return {'tbAchsGet': [q for q in _ach_ids(W_ACH) if _ach_claim(ctx, q) is not None]}

ACTIONS.update({
    'RouletteEnd': roulette_end, 'UnLockWaterGunGameItem': watergun_items, 'CompleteAchievement': watergun_achievement,
    'GetWaterGunLevelReward': watergun_level_reward, 'GetWaterGunAllLevelReward': watergun_all_level_rewards,
    'GetWaterGunAchReward': watergun_ach_reward, 'GetWaterGunAllAchReward': watergun_all_ach_rewards,
})

P, P_EXP, P_REWARD, P_GALLERY, P_SEED = 16000, 1, 2, 4, 6
P_ACH = 'house/GuessPoker/GuessPokerAchv'

def _p_level(ctx):
    exp, level = _get(ctx, P + P_EXP), 1
    rows = {int(r['Level']): int(r.get('Exp') or 0) for r in gamedata.table('house/GuessPoker/GuessPokerRewards')}
    while level < max(rows) and exp >= rows[level]:
        exp -= rows[level]; level += 1
    return level

def _p_mode(mode, players):
    return next((r for r in gamedata.table('house/GuessPoker/GuessPokerMode')
                 if int(r['ModeType']) == mode and int(r['PlayerNum']) == players), None)

def pub_enter(ctx, a):
    mode, players = _int(a, 'nModeType'), _int(a, 'nPlayerNum')
    row = _p_mode(mode, players)
    out = {'nModeType': mode, 'bIsGuide': a.get('bIsGuide'), 'bHasTry': a.get('bHasTry')}
    if not row or _p_level(ctx) < int(row.get('UnlockLv') or 0):
        return dict(out, sErr='error.BadParam')
    seed = random.randint(1, 999999999)
    _set(ctx, P + P_SEED, seed)
    ctx.account.p['HousePubGame'] = {'seed': seed, 'mode': mode, 'players': players, 'try': bool(a.get('bHasTry'))}
    blinds = [int(r['BlindID']) for r in gamedata.table('house/GuessPoker/GuessPokerBlind')]
    for b in a.get('tbBlind') or []:
        bid = int(b.get('nId') or 0) if isinstance(b, dict) else 0
        if bid in blinds:
            n = blinds.index(bid) + 1
            sid = P + P_GALLERY + (n - 1) // 30 if n > 30 else P + P_GALLERY
            bit = n - 30 if n > 30 else n
            _set(ctx, sid, _put_bits(_get(ctx, sid), bit, 1, 1))
    seen = sum(_bits(_get(ctx, P + P_GALLERY), i, 1) for i in range(1, 31)) + sum(_bits(_get(ctx, P + P_GALLERY + 1), i, 1) for i in range(1, 31))
    for q in _ach_of_type(P_ACH, 328):
        _ach_progress(ctx, q, seen)
    return dict(out, nSeed=seed)

def _avg(old, n, new):
    return (old * (n - 1) + int(new)) // n if n > 0 else int(new)

def _p_record(ctx, mode, players, win, rank, data):
    base = P + 10 + ((mode - 1) * 3 + players - 2) * 10
    v = _get(ctx, base + 1)
    games, wins = _bits(v, 0, 16) + 1, _bits(v, 16, 16) + (1 if win else 0)
    _set(ctx, base + 1, games | wins << 16)
    s = _get(ctx, base + 2)
    _set(ctx, base + 2, (_bits(s, 0, 16) + 1) if win else (_bits(s, 16, 16) + 1) << 16)
    if not data:
        return
    _set(ctx, base + 3, max(_get(ctx, base + 3), int(data.get('nScore') or 0)))
    for k, key, scale in ((4, 'nRank', 100), (5, 'nDoubt', 1), (6, 'nBeDoubt', 1), (7, 'nAveragePlayNum', 1), (8, 'nDrinkTrueRate', 1)):
        val = rank * 100 if k == 4 else int(data.get(key) or 0) * scale
        _set(ctx, base + k, _avg(_get(ctx, base + k), games, val))

def pub_settlement(ctx, a):
    game = ctx.account.p.get('HousePubGame') or {}
    win, rank = bool(a.get('bWin')), _int(a, 'nRank')
    if not game or _int(a, 'nSeed') != game.get('seed'):
        last = ctx.account.p.get('HousePubLast') or {}
        return {'bWin': last.get('bWin', win), 'nRank': last.get('nRank', rank), 'nExp': last.get('nExp', 0)}
    mode, players = game['mode'], game['players']
    row = _p_mode(mode, players) or {}
    table = list(row.get('TrialExp') if game.get('try') else row.get('RankExp') or [])
    exp = int(table[rank - 1]) if 1 <= rank <= len(table) else 0
    _set(ctx, P + P_EXP, _get(ctx, P + P_EXP) + exp)
    data = a.get('tbData') if isinstance(a.get('tbData'), dict) else {}
    _p_record(ctx, mode, players, win, rank, data)
    log = a.get('tbLog') if isinstance(a.get('tbLog'), dict) else {}
    life = log.get('RemainLife')
    for q in _ach_ids(P_ACH):
        r = _quest_row(q) or {}
        t, param = int(r.get('Type') or 0), (list(r.get('Param') or []) or [None])[0]
        hit = (t == 324 and param == mode) or (t == 326 and param == 1 and rank == 1) \
            or (t == 326 and param == 0 and rank == players) \
            or (t == 317 and win and rank == 1 and data.get('bNoJoker'))
        if t == 315 and not win:
            hit = (q == min(_ach_of_type(P_ACH, 315)) and str(life) == '2') or (q == max(_ach_of_type(P_ACH, 315)) and str(life) == '0')
        if hit:
            _ach_done(ctx, q)
        if t == 327:
            _ach_progress(ctx, q, int(data.get('nScore') or 0))
    ctx.account.p.pop('HousePubGame', None)
    _set(ctx, P + P_SEED, 0)
    out = {'bWin': win, 'nRank': rank, 'nExp': exp}
    ctx.account.p['HousePubLast'] = out
    return out

def pub_exit(ctx, a):
    game = ctx.account.p.pop('HousePubGame', None)
    if game:
        _p_record(ctx, game['mode'], game['players'], False, game['players'], None)
        _set(ctx, P + P_SEED, 0)
    return {}

def pub_level_reward(ctx, a):
    want, level = _int(a, 'nLevel'), _p_level(ctx)
    rows = {int(r['Level']): r for r in gamedata.table('house/GuessPoker/GuessPokerRewards')}
    got, levels = [], []
    for lv in (sorted(rows) if want == -1 else [want]):
        sid, bit = (P + P_REWARD, lv) if lv <= 30 else (P + P_REWARD + 1, lv - 30)
        if lv not in rows or lv > level or _bits(_get(ctx, sid), bit, 1):
            continue
        _set(ctx, sid, _put_bits(_get(ctx, sid), bit, 1, 1))
        got += _grant_list(ctx, [rows[lv].get('Reward')]); levels.append(lv)
    return {'tbReward': got, 'tbGetLevel': levels}

def pub_ach_reward(ctx, a):
    want, got = _int(a, 'nAchId'), []
    for q in (_ach_ids(P_ACH) if want == -1 else [want]):
        if q in _ach_ids(P_ACH):
            got += _ach_claim(ctx, q) or []
    return {'tbReward': got}

def pub_achievement(ctx, a):
    q = _int(a, 'nId')
    if q in _ach_ids(P_ACH):
        _ach_done(ctx, q)
    return {'nId': q}

ACTIONS.update({
    'PubGameEnter': pub_enter, 'PubGameSettlement': pub_settlement, 'PubGameMulExit': pub_exit,
    'PubGameGetReward': pub_level_reward, 'PubGameGetAchReward': pub_ach_reward, 'PubGameAchievementFinish': pub_achievement,
})

def _has_girl(ctx, girl):
    from .account import unpack_gdpl
    return any(unpack_gdpl(it['Template'])[:2] == (1, girl) for it in ctx.account.p['Items'])

def _has(ctx, g):
    return bool(g) and ctx.account.find_stack(*[int(x) for x in g[:4]]) is not None

def _not_yet(row):
    t = row.get('UnlockTime')
    return bool(t) and clock.now() < clock.parse(t)

def _claim_ach_list(ctx, table, want):
    got = []
    for q in (_ach_ids(table) if want == -1 else [want]):
        if q in _ach_ids(table):
            got += _ach_claim(ctx, q) or []
    return got

T = 17000
T_ACH = 'house/Throw/ThrowAchiev'

def throw_main(ctx, a):
    return {'tblockGirlList': [int(r['GirlID']) for r in gamedata.table('house/Throw/ThrowGirl') if _not_yet(r)]}

def throw_tutorial(ctx, a):
    i = max(0, _int(a, 'Index'))
    if i < 10:
        _set(ctx, T + 10 + i, 1)
    return {'Index': i}

def throw_settlement(ctx, a):
    mode, girl, fin = _int(a, 'nModeType'), _int(a, 'nGirlId'), _int(a, 'nFinishType')
    drinks = (a.get('tbUnlockDrink') or {}).get('nDrinkIDs') if isinstance(a.get('tbUnlockDrink'), dict) else []
    for d in drinks or []:
        if 1 <= int(d) <= 49:
            _set(ctx, T + 50 + int(d), _get(ctx, T + 50 + int(d)) + 1)
    if mode == 1 and fin == 1 and 1 <= girl <= 29:
        _set(ctx, T + 110 + girl, _get(ctx, T + 110 + girl) + 1)
        if not _int(a, 'nSkillInfo'):
            _set(ctx, T + 140 + girl, _get(ctx, T + 140 + girl) + 1)
        if _int(a, 'nOrderDrink') and _int(a, 'nOrderDrink') == _int(a, 'nPrepareDrink'):
            _set(ctx, T + 170 + girl, _get(ctx, T + 170 + girl) + 1)
    girls = {int(r['GirlID']): r for r in gamedata.table('house/Throw/ThrowGirl')}
    for g, r in girls.items():
        stars = list(r.get('StarTarget') or [])
        for n, q in enumerate(stars):
            _ach_progress(ctx, q, _get(ctx, T + (110, 140, 170)[n] + g) if n < 3 else 0)
    for q in _ach_of_type(T_ACH, 352):
        g = (list((_quest_row(q) or {}).get('Param') or []) or [0])[0]
        stars = list((girls.get(g) or {}).get('StarTarget') or [])
        if stars and all(_ach_get(ctx, s) >= 1 for s in stars):
            _ach_done(ctx, q)
    if mode == 2:
        _set(ctx, T + 2, max(_get(ctx, T + 2), _int(a, 'nScore')))
        for q in _ach_of_type(T_ACH, 353):
            _ach_progress(ctx, q, _get(ctx, T + 2))
        if a.get('bFinishGame'):
            for q in _ach_of_type(T_ACH, 371):
                p = (list((_quest_row(q) or {}).get('Param') or []) or [0])[0]
                if _int(a, 'nSkillNum') <= (0 if p == 1 else p):
                    _ach_done(ctx, q)
    for q in a.get('tbFinishAchievId') or []:
        if int(q) in _ach_ids(T_ACH):
            _ach_done(ctx, int(q))
    made = sum(1 for d in range(1, 50) if _get(ctx, T + 50 + d) >= 1)
    for q in _ach_of_type(T_ACH, 372):
        _ach_progress(ctx, q, made)
    if not a.get('bFinishGame'):
        ctx.reply_api = False
        return {}
    exp = 0
    row = next((r for r in gamedata.table('house/Throw/ThrowExp') if int(r['ID']) == mode), None)
    res = a.get('ExpResult') if isinstance(a.get('ExpResult'), dict) else {}
    if row and mode in (1, 2):
        ordered = list(res.get('bOrderDrink') or []) if (mode == 2 or fin == 1) else []
        gl = [int(x) for x in res.get('GirlID') or [girl] if x]
        made_n = 1 if fin == 1 else 0
        base = int(row.get('DefExp') or 0) + sum(int(row.get('MakeOrderExp') if o else row.get('MakeExp')) or 0 for o in ordered) \
            if ordered else int(row.get('DefExp') or 0) + made_n * int(row.get('MakeExp') or 0)
        g0 = gl[0] if gl else girl
        coef = 1 + (float(row.get('CardCoef') or 0) if _has_girl(ctx, g0) else 0) + (float(row.get('SkinCoef') or 0) if a.get('bUseSkin') else 0)
        exp = int(base * coef)
        _level_up(ctx, T + 3, T + 4, exp, gamedata.table('house/Throw/ThrowAward'))
    return {'nAddExp': exp}

def _ach_get(ctx, q):
    from . import quests
    return quests.get(ctx.account, ACH_GID, q)[0]

def throw_level_reward(ctx, a):
    rows = {int(r['Level']): r for r in gamedata.table('house/Throw/ThrowAward')}
    level, got = max(1, _get(ctx, T + 3)), []
    for lv in (sorted(rows) if a.get('bAll') else [_int(a, 'Level')]):
        if lv in rows and lv <= level and not _get(ctx, T + 20 + lv):
            _set(ctx, T + 20 + lv, 1)
            got += _grant_list(ctx, [rows[lv].get('Reward')])
    return {'tbReward': got}

def throw_ach_reward(ctx, a):
    return {'tbReward': _claim_ach_list(ctx, T_ACH, _int(a, 'nAchId'))}

A = 18000
A_ACH = 'house/coinpusher/coinpusher_achv'

def arcade_main(ctx, a):
    return {'tbUnlockGirlList': [int(r['GirlID']) for r in gamedata.table('house/coinpusher/coinpusher_girl') if not _not_yet(r)]}

def arcade_settlement(ctx, a):
    mode, rounds, score = _int(a, 'nModeType'), max(0, _int(a, 'nFinishRound')), max(0, _int(a, 'nMaxScore'))
    for c in a.get('tbConditionVal') or []:
        if isinstance(c, list) and len(c) >= 2 and 1 <= int(c[0]) <= 19:
            sid = A + 36 + int(c[0])
            _set(ctx, sid, max(_get(ctx, sid), int(c[1])) if int(c[0]) == 2 else _get(ctx, sid) + max(0, int(c[1])))
    slots = {}
    for i in range(56, 251):
        v = _get(ctx, A + i)
        if not v:
            break
        slots[(v & 0xff, (v >> 8) & 0xff)] = v >> 16
    for p in a.get('tbPropUse') or []:
        if isinstance(p, list) and len(p) >= 3:
            k = (int(p[0]) & 0xff, int(p[1]) & 0xff)
            slots[k] = min(0xffff, slots.get(k, 0) + max(0, int(p[2])))
    for i, ((t, pid), n) in enumerate(list(slots.items())[:195]):
        _set(ctx, A + 56 + i, t | pid << 8 | n << 16)
    girls = [int(g) for g in a.get('tbGirlDataList') or [] if int(g) > 0]
    unlock = {int(r['GirlID']): int(r.get('ChallengeUnlock') or 5) for r in gamedata.table('house/coinpusher/coinpusher_mode') if int(r.get('Type') or 0) == 1}
    if mode == 1:
        for g in girls:
            if 10 + g <= 35:
                _set(ctx, A + 10 + g, max(_get(ctx, A + 10 + g), rounds))
                if _get(ctx, A + 10 + g) >= unlock.get(g, 5) and g < 31:
                    _set(ctx, A + 5, _get(ctx, A + 5) | 1 << g)
    elif mode == 2:
        _set(ctx, A + 4, max(_get(ctx, A + 4), score))
    ach = a.get('tbAchvParam') if isinstance(a.get('tbAchvParam'), dict) else {}
    for q in _ach_ids(A_ACH):
        r = _quest_row(q) or {}
        t, prm = int(r.get('Type') or 0), list(r.get('Param') or [])
        if t == 388 and prm and _get(ctx, A + 10 + int(prm[0])) >= (int(prm[1]) if len(prm) > 1 else 5):
            _ach_done(ctx, q)
        elif t == 389:
            _ach_progress(ctx, q, _get(ctx, A + 4))
        elif t == 390:
            _ach_progress(ctx, q, int(ach.get('nHit') or 0))
        elif t == 392 and int(ach.get('nCoinTowerNum') or 0) >= 1:
            _ach_done(ctx, q)
        elif t == 393 and int(ach.get('nBombCoinTowerNum') or 0) >= 1:
            _ach_done(ctx, q)
        elif t == 394:
            _ach_progress(ctx, q, int(ach.get('nCumulativeRemoveCoinNum') or 0), add=True)
        elif t == 395 and int(ach.get('nUsePropNum') or 0) >= 5:
            _ach_done(ctx, q)
        elif t == 396 and 0 < int(ach.get('nUseLastRound') or 0) <= (int(prm[0]) if prm else 3):
            _ach_done(ctx, q)
    row = next((r for r in gamedata.table('house/coinpusher/coinpusher_exp') if int(r['ModeType']) == mode), {})
    skin = next((r.get('SkinID') for r in gamedata.table('house/coinpusher/coinpusher_girl') if girls and int(r['GirlID']) == girls[0]), None)
    coef = 1 + (float(row.get('ExpAddRole') or 0) if girls and _has_girl(ctx, girls[0]) else 0) + (float(row.get('ExpAddSkin') or 0) if _has(ctx, skin) else 0)
    exp = int(rounds * int(row.get('TurnExp') or 0) * coef)
    _set(ctx, A + 2, _get(ctx, A + 2) + exp)
    return {'nAddExp': exp}

def _a_level(ctx):
    exp, level = _get(ctx, A + 2), 1
    rows = {int(r['Level']): int(r.get('Exp') or 0) for r in gamedata.table('house/coinpusher/coinpusher_rewards')}
    while level < max(rows) and rows[level] and exp >= rows[level]:
        exp -= rows[level]; level += 1
    return level

def arcade_level_reward(ctx, a):
    want, level = _int(a, 'nLevel'), _a_level(ctx)
    rows = {int(r['Level']): r for r in gamedata.table('house/coinpusher/coinpusher_rewards')}
    got, levels = [], []
    for lv in (sorted(rows) if want == -1 else [want]):
        if lv in rows and lv <= min(level, 30) and not _bits(_get(ctx, A + 3), lv, 1):
            _set(ctx, A + 3, _put_bits(_get(ctx, A + 3), lv, 1, 1))
            got += _grant_list(ctx, [rows[lv].get('Reward')]); levels.append(lv)
    return {'tbReward': got, 'tbGetLevel': levels}

def arcade_ach_reward(ctx, a):
    return {'tbReward': _claim_ach_list(ctx, A_ACH, _int(a, 'nAchId'))}

ACTIONS.update({
    'GameEnterMainUI': throw_main, 'ThrowGameTutorialFinish': throw_tutorial, 'ThrowGameSettlement': throw_settlement,
    'ThrowGameGetLevelReward': throw_level_reward, 'ThrowGameGetAchReward': throw_ach_reward,
    'ArcadeGameEnterMainUI': arcade_main, 'ArcadeGameSettlement': arcade_settlement,
    'ArcadeGameGetLevelReward': arcade_level_reward, 'ArcadeGameGetAchReward': arcade_ach_reward,
})

def quest_ids():
    """Activity quests these games count themselves (kept out of quests._auto_complete)."""
    ids = set()
    for t in (W_ACH, P_ACH, T_ACH, A_ACH):
        ids |= set(_ach_ids(t))
    for r in gamedata.table('house/Throw/ThrowGirl'):
        ids |= {int(q) for q in r.get('StarTarget') or []}
    return ids
