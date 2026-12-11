"""Dorm life (House_Request FuncNames, routed from house.py): affection stories, atmosphere rewards, the daily talk,
rings, outfits, the custom wall, story puzzles placed in the dorm, and affection from stages.

Group 101, per girl g*50 + 0 affection (house.add_love), 2 affection stories read (bit Index; love_story Level needed,
TbAward once), 3 today's talk (daily_talk StoryId), 5/21/22 talks read (story i: bit 2*i of 5 for i <= 15, of 21 for
i - 15, of 22 for i - 30), 6 affection from the last stage, 7 outfit (npc_suit; NpcId 0 = the player at sid 7), 8
beach outfit, 24-29 outfit per area (AreaId | SuitId << 16). 2601 the girl with today's talk. From 3000: 102 + L//30
bit L%30 atmosphere level rewards claimed (house_level_reward Item), 174 + finger (1-10) rings, three per finger
(girl id at bits offset*10..+9). 19000 + (wall - 1) + i the custom wall (FurnitureTmpId | position << 16, up to 100).
A daily talk gives TALK_LOVE affection (+ the atmosphere's TalkAddEx %), a stage Vigour x 6 per team girl (+
FightAddEx %); at the top affection level every 10000 points can be traded for one 4-3-1-1 (GetGirlExLoveReward).
Overview area rewards are activity quests (house/dorm_overview TaskID). Story puzzles and wish-tree steps found in the
dorm complete their decrypt / wish-tree quest and push the script that ends the client's wait.
"""
import random
from . import clock, gamedata, rewards
from .account import unpack_gdpl
from .house import GID, PER_AREA, FAVOR, INFO, ROOM, NO_ROOM, LEVEL_REWARDS, HOUSE_LEVEL, ADD_EX, \
    _get, _set, _int, _bits, _put_bits, add_love

STORY_READ, TALK, TALK_READ, FIGHT_LOVE, SUIT, BEACH_SUIT, AREA_SUIT = 2, 3, (5, 21, 22), 6, 7, 8, 24
TALK_GIRL, RINGS, WALL = 2601, 174, 19000
TALK_LOVE, EX_LOVE_STEP, EX_LOVE_ITEM = 500, 10000, (4, 3, 1, 1)

def _push(ctx, api, arg):
    if hasattr(ctx, 'scripts'):
        ctx.scripts.append((api, arg))

def _grant(ctx, items):
    out = []
    for x in items or []:
        if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], int(x[4])):
            out.append([int(v) for v in x[:5]])
    return out

def _love_level(ctx, girl):
    return max(1, _bits(_get(ctx, girl * PER_AREA + FAVOR), 0, 11))

def _girls(ctx):
    return sorted({unpack_gdpl(it['Template'])[1] for it in ctx.account.p['Items']
                   if unpack_gdpl(it['Template'])[0] == 1 and 1 <= unpack_gdpl(it['Template'])[1] <= 50})

def _read_story(ctx, a):
    girl, idx = _int(a, 'GirlId'), _int(a, 'Index')
    row = next((r for r in gamedata.table('house/love_story') if int(r['GirlId']) == girl and int(r['Index']) == idx), None)
    sid = girl * PER_AREA + STORY_READ
    if not row or not 0 <= idx <= 30 or _love_level(ctx, girl) < int(row.get('Level') or 0):
        return {'GirlId': girl, 'Index': idx, 'tbReward': [], 'bSuccess': False}
    got = []
    if not _bits(_get(ctx, sid), idx, 1):
        _set(ctx, sid, _get(ctx, sid) | 1 << idx)
        got = _grant(ctx, row.get('TbAward'))
    return {'GirlId': girl, 'Index': idx, 'tbReward': got}

def _no_reply(ctx, a):
    ctx.reply_api = False
    return {}

def _level_reward(ctx, a):
    lv = _int(a, 'Level')
    row = next((r for r in gamedata.table('house/house_level_reward') if int(r['Level']) == lv), None)
    sid, bit = INFO + LEVEL_REWARDS + lv // 30, lv % 30
    if not row or lv > max(1, _bits(_get(ctx, INFO + HOUSE_LEVEL), 0, 11)) or _bits(_get(ctx, sid), bit, 1):
        return {'tbReward': []}
    _set(ctx, sid, _get(ctx, sid) | 1 << bit)
    return {'tbReward': _grant(ctx, row.get('Item'))}

def _ring(ctx, a):
    girl, pos, off = _int(a, 'RingId'), _int(a, 'RingPos'), _int(a, 'RingOffset')
    out = {'RingId': girl, 'RingPos': pos, 'RingOffset': off}
    if not 1 <= pos <= 10 or not 0 <= off <= 2:
        return {**out, 'bSuccess': False}
    if girl:
        row = next((r for r in gamedata.table('house/ring_item') if int(r['GirlId']) == girl), None)
        if not row or not ctx.account.find_stack(*[int(x) for x in row['tbGDPL'][:4]]):
            return {**out, 'bSuccess': False}
        for p in range(1, 11):
            for o in range(3):
                if _bits(_get(ctx, INFO + RINGS + p), o * 10, 10) == girl:
                    _set(ctx, INFO + RINGS + p, _put_bits(_get(ctx, INFO + RINGS + p), o * 10, 10, 0))
    _set(ctx, INFO + RINGS + pos, _put_bits(_get(ctx, INFO + RINGS + pos), off * 10, 10, girl))
    return out

def _talk_read(ctx, girl, story):
    k = (story - 1) // 15
    if not 1 <= story <= 45:
        return False, 0, 0
    sid = girl * PER_AREA + TALK_READ[k]
    bit = 2 * (story - 15 * k)
    return bool(_bits(_get(ctx, sid), bit, 1)), sid, bit

def _talk_ok(ctx, r):
    girl = int(r['GirlId'])
    if r.get('CheckIn') and _get(ctx, girl * PER_AREA + ROOM) in (0, NO_ROOM):
        return False
    if r.get('NeedItem') and not ctx.account.find_stack(*[int(x) for x in r['NeedItem'][:4]]):
        return False
    if r.get('PreLevel') and not ctx.account.get_attr(22, int(r['PreLevel'])):
        return False
    pre = r.get('PreStory')
    if isinstance(pre, list) and len(pre) >= 2 and not _talk_read(ctx, int(pre[0]), int(pre[1]))[0]:
        return False
    now = clock.now()
    if r.get('BeginTime') and now < (clock.parse(r['BeginTime']) or 0):
        return False
    return True

def talk_on_login(ctx):
    """Once a day (04:00) one owned girl gets a talk: an unread one she qualifies for, else a read one."""
    acc = ctx.account
    day = clock.dt(clock.now() - 4 * 3600).date().toordinal()
    if acc.p.get('HouseTalkDay') == day:
        return
    acc.p['HouseTalkDay'] = day; ctx.dirty = True
    old = _get(ctx, TALK_GIRL)
    if old:
        _set(ctx, old * PER_AREA + TALK, 0)
    girls = set(_girls(ctx))
    rows = [r for r in gamedata.table('house/daily_talk') if int(r['GirlId']) in girls and _talk_ok(ctx, r)]
    if not rows:
        _set(ctx, TALK_GIRL, 0)
        return
    unread = [r for r in rows if not _talk_read(ctx, int(r['GirlId']), int(r['StoryId']))[0]]
    r = random.choice(unread or rows)
    _set(ctx, TALK_GIRL, int(r['GirlId'])); _set(ctx, int(r['GirlId']) * PER_AREA + TALK, int(r['StoryId']))

def _talk(ctx, a):
    girl = _int(a, 'GirlId')
    story = _get(ctx, girl * PER_AREA + TALK) if 1 <= girl <= 50 else 0
    if not story:
        return {'GirlId': girl, 'EventId': 0, 'AddFavor': 0}
    _set(ctx, girl * PER_AREA + TALK, 0)
    done, sid, bit = _talk_read(ctx, girl, story)
    if sid and not done:
        _set(ctx, sid, _put_bits(_get(ctx, sid), bit, 2, 1))
    n = TALK_LOVE * (100 + _bits(_get(ctx, INFO + ADD_EX), 0, 10)) // 100
    pre, new = add_love(ctx, girl, n)
    out = {'GirlId': girl, 'EventId': story, 'AddFavor': n}
    if new != pre:
        out.update(PreLevel=pre, NewLevel=new)
    return out

def fight_love(ctx, team, vigor):
    """Affection for the girls of the team that cleared a stage costing `vigor` stamina."""
    if vigor <= 0 or team is None:
        return
    acc = ctx.account
    lu = next((x for x in acc.p.get('Solutions') or [] if x.get('Index') == int(team or 0)), None)
    if not lu:
        return
    base = int(vigor) * 6
    n = base * (100 + _bits(_get(ctx, INFO + ADD_EX), 10, 10)) // 100
    for i in (1, 2, 3):
        it = acc.item(int(lu.get(f'Member{i}') or 0))
        if not it:
            continue
        g = unpack_gdpl(it['Template'])
        if g[0] == 1 and 1 <= g[1] <= 50:
            _set(ctx, g[1] * PER_AREA + FIGHT_LOVE, base)
            add_love(ctx, g[1], n)

def _ex_love(ctx, a):
    girl = _int(a, 'GirlId')
    need = {int(r['Level']) for r in gamedata.table('house/love_level')}
    sid = girl * PER_AREA + FAVOR
    v = _get(ctx, sid) if 1 <= girl <= 50 else 0
    level, point = max(1, _bits(v, 0, 11)), _bits(v, 11, 20)
    n = point // EX_LOVE_STEP
    if level in need or not n:
        return {'tbRewards': []}
    _set(ctx, sid, _put_bits(v, 11, 20, point - n * EX_LOVE_STEP))
    rewards.grant(ctx, EX_LOVE_ITEM, n)
    return {'tbRewards': [[*EX_LOVE_ITEM, n]]}

def _overview(ctx, a):
    from . import quests
    row = next((r for r in gamedata.table('house/dorm_overview') if int(r['AreaID']) == _int(a, 'nAreaID')), None)
    if not row or not row.get('TaskID'):
        return {'sErr': 'ui.TxtNotOpen'}
    return {'tbReward': quests.claim_quests(ctx, [int(row['TaskID'])])}

def _suit_owned(ctx, npc, suit):
    row = next((r for r in gamedata.table('house/npc_suit') if int(r['NpcId']) == npc and int(r['SuitId']) == suit), None)
    if not row:
        return npc != 0
    return bool(row.get('AutoGet')) or bool(row.get('NeedItem') and ctx.account.find_stack(*[int(x) for x in row['NeedItem'][:4]]))

def _npc_suit(ctx, a):
    npc, suit = _int(a, 'NpcId'), _int(a, 'SuitId')
    if 0 <= npc <= 50 and suit > 0 and _suit_owned(ctx, npc, suit):
        _set(ctx, npc * PER_AREA + SUIT, suit)
    return {'NpcId': npc, 'SuitId': suit}

def _area_suit(ctx, a):
    npc, suit, area = _int(a, 'NpcId'), _int(a, 'SuitId'), _int(a, 'AreaId')
    if 0 <= npc <= 50 and area > 0:
        sids = [npc * PER_AREA + AREA_SUIT + i for i in range(6)]
        sid = next((s for s in sids if _bits(_get(ctx, s), 0, 16) == area), None) or \
            next((s for s in sids if not _get(ctx, s)), None)
        if sid:
            _set(ctx, sid, area | suit << 16)
    return {'NpcId': npc, 'SuitId': suit}

def _beach_suit(ctx, a):
    npc, suit = _int(a, 'NpcId'), _int(a, 'SuitId')
    if 0 <= npc <= 50:
        _set(ctx, npc * PER_AREA + BEACH_SUIT, suit)
    return {'NpcId': npc, 'SuitId': suit}

def _wall(ctx, a):
    wall = _int(a, 'nWallId')
    layout = a.get('tbLayout') if isinstance(a.get('tbLayout'), list) else None
    if wall < 1 or layout is None or len(layout) > 100:
        return {'sErr': 'ui.TxtNotOpen'}
    for i in range(100):
        e = layout[i] if i < len(layout) and isinstance(layout[i], list) and len(layout[i]) >= 2 else None
        v = (int(e[0]) & 0xffff) | (int(e[1]) & 0xffff) << 16 if e else 0
        if _get(ctx, WALL + wall - 1 + i) != v:
            _set(ctx, WALL + wall - 1 + i, v)
    return {'nWallId': wall}

def _puzzle_task(ctx, a):
    from . import decrypt
    uid = _int(a, 'Index')
    row = next((r for r in gamedata.table('achievement/quest_s') if int(r.get('UniqueID') or 0) == uid), None)
    if row:
        res = decrypt.set_completed(ctx, {'nID': int(row['ID']), 'Value': int(row.get('CheckValue') or 1)})
        if res:
            _push(ctx, 'DecryptLogic_SetCompleted', res)
    return {}

def _wish_task(ctx, a):
    from . import starwish
    qid = _int(a, 'Index')
    q = starwish._quests().get(qid) or {}
    starwish._complete(ctx, qid, int(q.get('CheckValue') or 1))
    _push(ctx, 'StarWish_SetStoryQuestCompleted', {'nID': qid, 'bShowPop': bool(a.get('bShowPop'))})
    return {}

ACTIONS = {
    'ReadGirlLoveStory': _read_story, 'LogHouseStoryFinish': _no_reply, 'GetHouseLevelReward': _level_reward,
    'SetPlayerRingInfo': _ring, 'DoDailyTalk': _talk, 'GetGirlExLoveReward': _ex_love,
    'HouseOverviewGetReward': _overview, 'ChangeNpcSuit': _npc_suit, 'ChangeNpcSuitByAreaId': _area_suit,
    'ChangeGirlBeachSuitId': _beach_suit, 'CustomWallSave': _wall, 'CompleteHousePuzzleTask': _puzzle_task,
    'CompleteStarWishTask': _wish_task,
}
