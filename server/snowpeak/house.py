"""The dorm (House_Request {FuncName, ...}): client House/HouseMessageHandle.lua routes the reply by its FuncName
(a callback the sender registered under the request's name, or HouseMessageHandle.<FuncName>); only a reply it can
route closes the connection spinner, so every request is answered under the name the client handles (FUNC_REPLY;
requests sent with a callback keep their own name). Replies echo the request's parameters; games get a seed. The
minigames (massage, water gun, bar cards, drink throwing, coin pusher) live in house_games.py. Room layout after
MikuSB's House handlers (MIT, reference/MikuSB).

Dorm attributes live in group 101 (client HouseStorage): per girl/area g at g*50 + offset (0 affection: level bits
0-10, points 11-30, house/love_level NeedPoint per level; 1 room number; 10-19 furniture counts, 3 bits per
support_furniture Index; 20 chosen furniture of each FurniturePos group, 3 bits per group; 23 folded furniture
bits), bedroom slots at 2550 + room (the girl living there), shared dorm data from 3000 (1-30 parts lying in the
dorm as drop_points PosIds, 29 first parts placed, 30 + clip parts owned (bits 0-14 found, 15-30 from friends),
135 + LimitId shop buys (LimitId 1 at 136, a client quirk), 186/188 start areas). Furniture of the other areas:
health room 10010+, hot spring 15001+, bar 16101+, beach 17101+, any later area 30000 + its rank * 10.

Implemented: the furniture shop (ExchangeGift: furniture coin or Gold, sale price inside SaleOff dates, buy limits),
gifts (GiveGiftToArea: furniture count, affection, the gift item spent), furniture swap and fold, rooms
(GirlRegister spends a key card 5-26-1-4; move, leave, swap), start areas, and parts lying in the dorm
(CollectDrop/QuickCollectDrop; a few new parts every day from 04:00, drops_on_login).
"""
import random
from . import clock, gamedata
from .handlers import ERROR_REPLY, rpc

GID = 101
FUNC_REPLY = {
    'ChangeGirlBeachSuitId': 'ChangeGirlBeachSuitIdSuccess', 'ChangeNpcSuitByAreaId': 'ChangeNpcSuitByAreaIdRsp',
    'SetGroupFurIndex': 'SetGroupFurSuccess', 'RouletteEnd': 'RouletteEndRsp',
    'UnLockWaterGunGameItem': 'UnLockWaterGunGameItemRsp', 'ChangeNpcSuit': 'ChangeNpcSuitSuccess',
    'GiveGiftToArea': 'GiveGiftToAreaSuccess', 'BuyRefreshMapTimes': 'BuyRefreshMapTimesSuccess',
    'CompleteHousePuzzleTask': 'CompleteHousePuzzleTaskSuccess', 'CompleteStarWishTask': 'CompleteStarWishTaskSuccess',
    'SetPlayerRingInfo': 'SetPlayerRingInfoSuccess', 'ReadGirlLoveStory': 'ReadGirlLoveStorySuccess',
    'GirlRoomChange': 'GirlRoomChangeSuccess', 'GirlRegister': 'GirlRegisterSuccess',
    'ExchangeGift': 'ExchangeGiftRsp', 'CompleteAchievement': 'CompleteAchievementRsp',
    'ExchangeClip': 'ExchangeClipSuccess', 'FreeRefreshMap': 'FreeRefreshMapSuccess',
    'GetGirlExLoveReward': 'GetGirlExLoveRewardSuccess', 'GetHouseLevelReward': 'GetHouseLevelRewardSuccess',
    'GetGirlMassageHardLevelReward': 'GetGirlMassageHardLevelRewardRsp', 'GetMassageLevelReward': 'GetMassageLevelRewardRsp',
    'MassageSuccess': 'MassageSuccessRsp', 'GetSendClipReward': 'GetSendClipRewardRsp',
    'GetWaterGunLevelReward': 'GetWaterGunLevelRewardRsp', 'GetWaterGunAllLevelReward': 'GetWaterGunAllLevelRewardRsp',
    'GetWaterGunAchReward': 'GetWaterGunAchRewardRsp', 'GetWaterGunAllAchReward': 'GetWaterGunAllAchRewardRsp',
    'RouletteChooseLog': 'RouletteChooseLogRsp', 'RouletteExitLog': 'RouletteExitLogRsp',
    'SetWishClipId': 'SetWishClipIdSuccess', 'SetBornArea': 'OnSetBornAreaSuccess',
    'ChangeFurnitureFoldByTmpId': 'FurnitureFoldChangeSuccess', 'GetPuzzleMapReward': 'GetPuzzleRewardSuccess',
    'CollectDrop': 'GetRandomClipSuccess', 'QuickCollectDrop': 'QuickGetRandomClipSuccess',
    'GetClipsFromFriend': 'GetClipSuccess', 'GiveClipToFriend': 'GiveClipSuccess',
    'ThrowGameTutorialFinish': 'ThrowTutorialFinish', 'ThrowGameGetLevelReward': 'ThrowGameGetReward', 'ThrowGameGetAchReward': 'ThrowGameGetReward',
}
SEEDED = {'ArcadeGameEnter', 'PubGameEnter', 'ThrowGameEnter'}
PER_AREA, FAVOR, ROOM, FUR, GROUP, FOLD, NO_ROOM = 50, 0, 1, 10, 20, 23, 100
BEDROOMS, ROOMS_PER_FLOOR = 2550, 8
INFO, DROPS, DROPS_FIRST, CLIPS, SHOP_BUYS, BORN_GIRL, BORN = 3000, 0, 29, 30, 135, 186, 188
DROP_SLOTS, DROPS_PER_DAY, CLIP_MAX = 15, 5, 200
HOUSE_LEVEL, LEVEL_FRAC, LEVEL_REWARDS, ADD_EX, CLIP_EX = 100, 101, 102, 111, 123
FUR_COIN, GOLD_SID, KEY_CARD = 13 * 2 + 1, 5, (5, 26, 1, 4)
CUR_GID = 1
AREA_FUR = {51: 10010, 60: 15001, 70: 16101, 80: 17101}
AREA_TYPES = [0, 51, 60, 70, 80, 90]

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    ctx.account.set_attr(GID, sid, int(v) & 0xffffffff); ctx.sync.attr(GID, sid, int(v) & 0xffffffff); ctx.dirty = True

def _int(a, k):
    try:
        return int(a.get(k) or 0)
    except (TypeError, ValueError):
        return 0

def _bits(v, lo, n):
    return (v >> lo) & ((1 << n) - 1)

def _put_bits(v, lo, n, x):
    m = ((1 << n) - 1) << lo
    return (v & ~m) | ((int(x) << lo) & m)

def _cash(ctx, sid):
    return ctx.account.get_attr(CUR_GID, sid)

def _add_cash(ctx, sid, n):
    v = max(0, _cash(ctx, sid) + int(n))
    ctx.account.set_attr(CUR_GID, sid, v); ctx.sync.attr(CUR_GID, sid, v); ctx.dirty = True

def _fur_index(area, tmp):
    return next((int(r['Index']) for r in gamedata.table('house/support_furniture')
                 if int(r.get('AreaId') or -1) == area and int(r.get('FurnitureTmpId') or 0) == tmp), -1)

def _fur_slot(area, index):
    if 0 <= area <= 50:
        main = index // 10 + FUR
        return (area * PER_AREA + main if main < GROUP else None), index % 10
    base = AREA_FUR.get(area)
    if base is None:
        if area not in AREA_TYPES:
            return None, 0
        base = 30000 + AREA_TYPES.index(area) * 10
    return base + index // 10, index % 10

def add_furniture(ctx, area, tmp, n=1):
    sid, sub = _fur_slot(area, _fur_index(area, tmp))
    if sid is None or _fur_index(area, tmp) < 0:
        return False
    v = _get(ctx, sid)
    _set(ctx, sid, _put_bits(v, sub * 3, 3, min(7, _bits(v, sub * 3, 3) + n)))
    return True

def add_love(ctx, girl, n):
    """Affection for a girl (love_level NeedPoint per level; points keep growing at the top level); a tenth of it
    goes to the dorm atmosphere. Returns (level before, level after)."""
    if not 1 <= girl <= 50 or n <= 0:
        return 0, 0
    need = {int(r['Level']): int(r['NeedPoint']) for r in gamedata.table('house/love_level')}
    v = _get(ctx, girl * PER_AREA + FAVOR)
    pre = max(1, _bits(v, 0, 11))
    level, point = pre, _bits(v, 11, 20) + int(n)
    while level in need and point >= need[level]:
        point -= need[level]; level += 1
    _set(ctx, girl * PER_AREA + FAVOR, _put_bits(_put_bits(0, 0, 11, level), 11, 20, min(point, (1 << 20) - 1)))
    add_atmosphere(ctx, n / 10)
    return pre, level

def add_atmosphere(ctx, n):
    """Dorm atmosphere 3100 (level bits 0-10, points 11-30; fraction x10000 in 3101), house_level NeedPoint per
    level up to 30; a new level sets the bonuses of house_level_reward (3111 talk % | fight % << 10 | parts per day
    << 20, 3123 parts lying | special part % << 10)."""
    total = _get(ctx, INFO + LEVEL_FRAC) / 10000 + float(n)
    whole = int(total)
    _set(ctx, INFO + LEVEL_FRAC, int(round((total - whole) * 10000)))
    if whole <= 0:
        return
    need = {int(r['Level']): int(r['NeedPoint']) for r in gamedata.table('house/house_level')}
    v = _get(ctx, INFO + HOUSE_LEVEL)
    pre = max(1, _bits(v, 0, 11))
    level, point = pre, _bits(v, 11, 20) + whole
    while level in need and point >= need[level]:
        point -= need[level]; level += 1
    _set(ctx, INFO + HOUSE_LEVEL, _put_bits(_put_bits(0, 0, 11, level), 11, 20, min(point, (1 << 20) - 1)))
    if level != pre:
        level_bonuses(ctx)

def level_bonuses(ctx):
    level = max(1, _bits(_get(ctx, INFO + HOUSE_LEVEL), 0, 11))
    val = {}
    for r in sorted(gamedata.table('house/house_level_reward'), key=lambda r: int(r['Level'])):
        if int(r['Level']) <= level:
            for k in ('TalkAddEx', 'FightAddEx', 'DropNum', 'ClipsInSceneExNum', 'SpClipDropPercentEx'):
                if r.get(k):
                    val[k] = int(r[k])
    a = val.get('TalkAddEx', 0) | val.get('FightAddEx', 0) << 10 | val.get('DropNum', 0) << 20
    b = val.get('ClipsInSceneExNum', 0) | val.get('SpClipDropPercentEx', 0) << 10
    if a != _get(ctx, INFO + ADD_EX):
        _set(ctx, INFO + ADD_EX, a)
    if b != _get(ctx, INFO + CLIP_EX):
        _set(ctx, INFO + CLIP_EX, b)

def _exchange_gift(ctx, a):
    idx, gold = _int(a, 'Index'), bool(a.get('UseGold'))
    row = next((r for r in gamedata.table('house/gift_exchange') if int(r.get('Index') or 0) == idx), None)
    if not row or not row.get('Gift'):
        return {'Award': []}
    lim, limit = int(row.get('LimitId') or 0), int(row.get('LimitCount') or 0)
    lsid = (SHOP_BUYS + 1 if lim == 1 else INFO + SHOP_BUYS + lim) if 0 < lim <= 29 else None
    if lsid and limit and _get(ctx, lsid) >= limit:
        return {'Award': []}
    price = int(row.get('NeedGold') or 0) if gold else int(row.get('NeedMoney') or 0)
    now = clock.now()
    if row.get('SaleOffScale') and clock.parse(row.get('SaleOffBeginTime')) <= now <= clock.parse(row.get('SaleOffEndTime')):
        price = price * int(row['SaleOffScale']) // 100
    sid = GOLD_SID if gold else FUR_COIN
    if _cash(ctx, sid) < price:
        return {'Award': []}
    from . import rewards
    g = [int(x) for x in row['Gift'][:4]]
    if not rewards.grant(ctx, g, 1):
        return {'Award': []}
    _add_cash(ctx, sid, -price)
    if lsid:
        _set(ctx, lsid, _get(ctx, lsid) + 1)
    return {'Award': [[*g, 1]]}

def _give_gift(ctx, a):
    from . import items
    area, added, gift_id, levels = _int(a, 'AreaId'), [], 0, None
    gifts = {int(r['GiftId']): r for r in gamedata.table('house/gift')}
    tmpl = gamedata.by_id_gdpl('item/templates/dorm_gift')
    for x in a.get('tbGDPLN') or []:
        if not isinstance(x, list) or len(x) < 4:
            continue
        g = tuple(int(v) for v in x[:4])
        it = ctx.account.find_stack(*g)
        gid = int((tmpl.get(g) or {}).get('Param1') or 0)
        row = gifts.get(gid)
        if not it or not row:
            continue
        tmp = int(row.get('FurnitureTmpId') or 0)
        if tmp and not add_furniture(ctx, area, tmp):
            continue
        items.consume(ctx, it, 1)
        pre, new = add_love(ctx, area, int(row.get('AddLoveNum') or 0))
        add_atmosphere(ctx, int(row.get('AddHouseLoveNum') or 0))
        levels = levels or (pre, new) if new else levels
        if tmp:
            added.append(tmp)
        gift_id = gift_id or gid
    out = {'AddFurList': added, 'GiftId': gift_id}
    if levels and levels[1] != levels[0]:
        out.update(GirlId=area, PreLevel=levels[0], NewLevel=levels[1])
    return out

def _group_of(area, tmp):
    for r in gamedata.table('house/FurniturePos'):
        if int(r.get('AreaId') or -1) == area and tmp in (r.get('FurnitureTmpId') or []):
            return int(r['GroupId']), list(r['FurnitureTmpId'])
    return 0, []

def _set_fold(ctx, area, tmp, fold):
    idx = _fur_index(area, tmp)
    if 1 <= area <= 50 and 0 <= idx <= 30:
        sid = area * PER_AREA + FOLD
        _set(ctx, sid, _put_bits(_get(ctx, sid), idx, 1, 1 if fold else 0))

def _set_group(ctx, a):
    area, group, index = _int(a, 'AreaId'), _int(a, 'GroupId'), _int(a, 'Index')
    row = next((r for r in gamedata.table('house/FurniturePos')
                if int(r.get('AreaId') or -1) == area and int(r.get('GroupId') or 0) == group), None)
    if not row or not 1 <= group <= 10 or not 1 <= index <= len(row.get('FurnitureTmpId') or []):
        return {}
    sid = area * PER_AREA + GROUP
    _set(ctx, sid, _put_bits(_get(ctx, sid), (group - 1) * 3, 3, index))
    for i, tmp in enumerate(row['FurnitureTmpId'], 1):
        _set_fold(ctx, area, int(tmp), i != index)
    return {}

def _fold(ctx, a):
    area, tmp, fold = _int(a, 'AreaId'), _int(a, 'TmpId'), bool(a.get('IsFold'))
    _set_fold(ctx, area, tmp, fold)
    group, members = _group_of(area, tmp)
    if group and not fold:
        sid = area * PER_AREA + GROUP
        _set(ctx, sid, _put_bits(_get(ctx, sid), (group - 1) * 3, 3, members.index(tmp) + 1))
    return {}

def _room_of(ctx, girl):
    return _get(ctx, girl * PER_AREA + ROOM)

def _move(ctx, girl, room):
    old = _room_of(ctx, girl)
    other = _get(ctx, BEDROOMS + room)
    _set(ctx, BEDROOMS + room, girl); _set(ctx, girl * PER_AREA + ROOM, room)
    if 1 <= old < NO_ROOM and old != room:
        _set(ctx, BEDROOMS + old, other if other and other != girl else 0)
        if other and other != girl:
            _set(ctx, other * PER_AREA + ROOM, old)
    elif other and other != girl:
        _set(ctx, other * PER_AREA + ROOM, NO_ROOM)
    return old

def _register(ctx, a):
    from . import items
    girl, floor = _int(a, 'GirlId'), max(2, _int(a, 'FloorId'))
    if not 1 <= girl <= 50 or 1 <= _room_of(ctx, girl) < NO_ROOM:
        return {}
    key = ctx.account.find_stack(*KEY_CARD)
    if not key or int(key.get('Count') or 0) < 1:
        return {}
    first = (floor - 2) * ROOMS_PER_FLOOR + 1
    room = next((r for r in range(first, min(first + ROOMS_PER_FLOOR, 51)) if not _get(ctx, BEDROOMS + r)), 0) \
        or next((r for r in range(1, 51) if not _get(ctx, BEDROOMS + r)), 0)
    if not room:
        return {}
    items.consume(ctx, key, 1)
    _move(ctx, girl, room)
    return {'FloorId': (room - 1) // ROOMS_PER_FLOOR + 2}

def _bedroom(ctx, name, a):
    girl = _int(a, 'GirlId')
    if name == 'SetBedroomGirlId' and 1 <= girl <= 50 and 1 <= _int(a, 'BedroomId') <= 50:
        _move(ctx, girl, _int(a, 'BedroomId'))
    elif name == 'GirlRoomChange' and 1 <= girl <= 50 and 1 <= _int(a, 'RoomId') <= 50:
        return {'OldRoomId': _move(ctx, girl, _int(a, 'RoomId')), 'NewRoomId': _int(a, 'RoomId')}
    elif name == 'GirlLeaveRoom' and 1 <= girl <= 50:
        room = _room_of(ctx, girl)
        if 1 <= room < NO_ROOM and _get(ctx, BEDROOMS + room) == girl:
            _set(ctx, BEDROOMS + room, 0)
        _set(ctx, girl * PER_AREA + ROOM, NO_ROOM)
    elif name == 'ExchangeRoomGirl':
        r1, r2 = _int(a, 'RoomId1'), _int(a, 'RoomId2')
        if 1 <= r1 <= 50 and 1 <= r2 <= 50 and r1 != r2:
            g1, g2 = _get(ctx, BEDROOMS + r1), _get(ctx, BEDROOMS + r2)
            _set(ctx, BEDROOMS + r1, g2); _set(ctx, BEDROOMS + r2, g1)
            if g1:
                _set(ctx, g1 * PER_AREA + ROOM, r2)
            if g2:
                _set(ctx, g2 * PER_AREA + ROOM, r1)
    return {}

def _clip_total(ctx):
    v = [_get(ctx, INFO + CLIPS + c) for c in _clip_ids()]
    return sum(_bits(x, 0, 15) + _bits(x, 15, 16) for x in v)

def _clip_ids():
    return sorted({int(r['ClipId']) for r in gamedata.table('house/puzzle/clips')})

def _roll_clip(rng):
    rows = {}
    for r in gamedata.table('house/puzzle/clips'):
        if int(r.get('CanGetByDrop') or 0) and int(r.get('DropWeight') or 0):
            rows.setdefault(int(r['ClipId']), int(r['DropWeight']))
    if not rows:
        return 0
    return rng.choices(list(rows), weights=list(rows.values()))[0]

def _add_clip(ctx, clip, n=1):
    sid = INFO + CLIPS + clip
    v = _get(ctx, sid)
    _set(ctx, sid, _put_bits(v, 0, 15, min((1 << 15) - 1, _bits(v, 0, 15) + n)))

def _pick(ctx, pos, rng):
    for i in range(1, 31):
        if _get(ctx, INFO + DROPS + i) == pos and i != DROPS_FIRST:
            _set(ctx, INFO + DROPS + i, 0)
            clip = _roll_clip(rng) if _clip_total(ctx) < CLIP_MAX else 0
            if clip:
                _add_clip(ctx, clip)
            return clip
    return 0

def _collect(ctx, a):
    pos = _int(a, 'PosId')
    return {'PosId': pos, 'ClipId': _pick(ctx, pos, random.Random())}

def _quick_collect(ctx, a):
    rng, cleared, got = random.Random(), [], {}
    for pos in a.get('tbPosIdList') or []:
        try:
            pos = int(pos)
        except (TypeError, ValueError):
            continue
        clip = _pick(ctx, pos, rng)
        cleared.append(pos)
        if clip:
            got[clip] = got.get(clip, 0) + 1
    return {'tbClearList': cleared, 'tbRetClip': [[c, n] for c, n in sorted(got.items())]}

def drops_on_login(ctx):
    """Lay new parts in the dorm once a day (04:00): DROPS_PER_DAY (more with the atmosphere level's DropNum) into free places, at most DROP_SLOTS (or ClipsInSceneExNum) lying;
    the first time all of them, plus the starting parts (clips DefaultNum) when the player owns none."""
    acc = ctx.account
    day = clock.dt(clock.now() - 4 * 3600).strftime('%Y-%m-%d')
    if acc.p.get('HouseDropDay') == day:
        return
    acc.p['HouseDropDay'] = day; ctx.dirty = True
    first = _bits(_get(ctx, INFO + DROPS_FIRST), 0, 1) == 0
    if first:
        _set(ctx, INFO + DROPS_FIRST, 1)
        if _clip_total(ctx) == 0:
            for r in gamedata.table('house/puzzle/clips'):
                if int(r.get('DefaultNum') or 0):
                    _add_clip(ctx, int(r['ClipId']), int(r['DefaultNum']))
    slots = [i for i in range(1, min(28, max(DROP_SLOTS, _bits(_get(ctx, INFO + CLIP_EX), 0, 10))) + 1)]
    lying = {_get(ctx, INFO + DROPS + i) for i in slots} - {0}
    free = [i for i in slots if not _get(ctx, INFO + DROPS + i)]
    places = [int(r['PosId']) for r in gamedata.table('house/puzzle/drop_points') if int(r['PosId']) not in lying]
    rng = random.Random()
    rng.shuffle(places)
    for i in free[:len(slots) if first else max(DROPS_PER_DAY, _bits(_get(ctx, INFO + ADD_EX), 20, 10))]:
        if not places:
            break
        _set(ctx, INFO + DROPS + i, places.pop())

def _born_area(ctx, a):
    _set(ctx, INFO + BORN, _int(a, 'BornArea')); _set(ctx, INFO + BORN_GIRL, _int(a, 'BornArea_Girl'))
    return {}

ACTIONS = {
    'ExchangeGift': _exchange_gift, 'GiveGiftToArea': _give_gift, 'SetGroupFurIndex': _set_group,
    'ChangeFurnitureFoldByTmpId': _fold, 'GirlRegister': _register, 'CollectDrop': _collect,
    'QuickCollectDrop': _quick_collect, 'SetBornArea': _born_area,
    'GetClipsFromFriend': lambda ctx, a: {'tbPiece': []},
    **{n: (lambda n: lambda ctx, a: _bedroom(ctx, n, a))(n)
       for n in ('SetBedroomGirlId', 'GirlRoomChange', 'GirlLeaveRoom', 'ExchangeRoomGirl')},
}

def _error_reply(a):
    name = (a or {}).get('FuncName') if isinstance(a, dict) else None
    return {'FuncName': FUNC_REPLY.get(name, name), 'bSuccess': False, 'nResult': 1} if name else {}

@rpc('House_Request')
def house_request(ctx, a):
    a = a or {}
    name = a.get('FuncName')
    if not name:
        ctx.reply_api = False
        return None
    out = {'bSuccess': True, 'nResult': 0}
    out.update({k: v for k, v in a.items() if k not in ('FuncName', 'tblog')})
    if name in SEEDED:
        out['nSeed'] = random.randint(1, 999999999)
    if name in ACTIONS:
        out.update(ACTIONS[name](ctx, a) or {})
        if ctx.reply_api is False:
            return None
    out['FuncName'] = FUNC_REPLY.get(name, name)
    return out

# ---------- Heartfelt Messages (event 35's dorm activity): client Activity/RoleFestivalMessage.lua, group 72 ----------
# sid 1 open period (house/MessageActivity/ActivityTime; 0 = closed, which locked the entry), 100+n reward for n
# messages read claimed, 1000+npc message unlocked, 3000+npc message read. Offline every message of the period is
# unlocked at once (the original opened them over several days).
MSG_GID, M_ACT, M_REWARD, M_OPEN, M_READ = 72, 1, 100, 1000, 3000

def _msg_set(ctx, sid, v):
    ctx.account.set_attr(MSG_GID, sid, v); ctx.sync.attr(MSG_GID, sid, v); ctx.dirty = True

def messages_on_login(ctx):
    from .features import open_row
    from . import gamedata
    row = open_row('house/MessageActivity/ActivityTime', 'StartTime', 'EndTime')
    act = int(row['ActivityID']) if row else 0
    if ctx.account.get_attr(MSG_GID, M_ACT) != act:
        _msg_set(ctx, M_ACT, act)
    for r in gamedata.table('house/MessageActivity/MessageContent') if act else []:
        if r.get('ActivityID') == act and ctx.account.get_attr(MSG_GID, M_OPEN + int(r['NpcID'])) != 1:
            _msg_set(ctx, M_OPEN + int(r['NpcID']), 1)

@rpc('Activity_SetRoleFestivalMessageBeRead')
def message_read(ctx, a):
    girl = int((a or {}).get('nGirlId') or 0)
    if girl:
        _msg_set(ctx, M_READ + girl, 1)
    ctx.reply_api = 'SetRoleFestivalMessageBeReadSuccess'
    return {'nGirlId': girl}

@rpc('Activity_GetRoleFestivalLevelReward')
def message_reward(ctx, a):
    from . import gamedata, rewards
    a = a or {}
    act, num = int(a.get('nId') or 0), int(a.get('nMessageNum') or 0)
    ctx.reply_api = 'GetRoleFestivalLevelRewardSuccess'
    read = sum(1 for r in gamedata.table('house/MessageActivity/MessageContent')
               if r.get('ActivityID') == act and ctx.account.get_attr(MSG_GID, M_READ + int(r['NpcID'])) == 1)
    row = next((r for r in gamedata.table('house/MessageActivity/ActivityRewards')
                if r.get('ActivityID') == act and r.get('MessageNum') == num), None)
    if not row or read < num or ctx.account.get_attr(MSG_GID, M_REWARD + num) == 1:
        return {'tbRewards': []}
    got = [x[:5] for x in row.get('Rewards') or [] if rewards.grant(ctx, x[:4], x[4])]
    _msg_set(ctx, M_REWARD + num, 1)
    return {'tbRewards': got}

from . import house_games
ACTIONS.update(house_games.ACTIONS)
from . import house_puzzle
ACTIONS.update(house_puzzle.ACTIONS)
from . import house_life
ACTIONS.update(house_life.ACTIONS)

ERROR_REPLY['House_Request'] = _error_reply
