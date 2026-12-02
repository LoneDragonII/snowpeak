"""The dorm (House_Request {FuncName, ...}): client House/HouseMessageHandle.lua routes the reply by its FuncName
(a registered callback, or HouseMessageHandle.<FuncName>). Every dorm action gets a success reply echoing its
parameters, with the reply name the client expects (FUNC_REPLY); games get a seed, and the arcade game keeps its
records. Reply names and the arcade record layout follow MikuSB's House handlers (MIT, reference/MikuSB).
Dorm attributes live in group 101 (client HouseStorage); arcade records from sid 18000.
"""
import random
from .handlers import rpc

GID = 101
FUNC_REPLY = {
    'ChangeGirlBeachSuitId': 'ChangeGirlBeachSuitIdSuccess', 'ChangeNpcSuitByAreaId': 'ChangeNpcSuitByAreaIdRsp',
    'SetGroupFurIndex': 'SetGroupFurSuccess', 'RouletteEnd': 'RouletteEndRsp',
    'UnLockWaterGunGameItem': 'UnLockWaterGunGameItemRsp', 'ChangeNpcSuit': 'ChangeNpcSuitSuccess',
    'GiveGiftToArea': 'GiveGiftToAreaSuccess', 'BuyRefreshMapTimes': 'BuyRefreshMapTimesSuccess',
    'CompleteHousePuzzleTask': 'CompleteHousePuzzleTaskSuccess', 'CompleteStarWishTask': 'CompleteStarWishTaskSuccess',
    'SetPlayerRingInfo': 'SetPlayerRingInfoSuccess', 'ReadGirlLoveStory': 'ReadGirlLoveStorySuccess',
    'GirlRoomChange': 'GirlRoomChangeSuccess', 'GirlRegister': 'GirlRegisterSuccess',
}
SEEDED = {'ArcadeGameEnter', 'PubGameEnter', 'ThrowGameEnter'}
ARCADE, A_EXP, A_ENDLESS, A_ENDLESS_GIRLS, A_NORMAL, A_COND = 18000, 2, 4, 5, 10, 36
ARCADE_GIRLS = [1, 5, 13, 23, 10]

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    ctx.account.set_attr(GID, sid, int(v) & 0xffffffff); ctx.sync.attr(GID, sid, int(v) & 0xffffffff); ctx.dirty = True

def _arcade_settlement(ctx, a):
    mode, rounds, score = int(a.get('nModeType') or 0), max(0, int(a.get('nFinishRound') or 0)), max(0, int(a.get('nMaxScore') or 0))
    for c in a.get('tbConditionVal') or []:
        if isinstance(c, list) and len(c) >= 2 and 0 <= int(c[0]) <= 19 and int(c[1]) > _get(ctx, ARCADE + A_COND + int(c[0])):
            _set(ctx, ARCADE + A_COND + int(c[0]), int(c[1]))
    exp = 0
    girls = [int(g) for g in a.get('tbGirlDataList') or [] if int(g) > 0]
    if mode == 1:
        for g in girls:
            if A_NORMAL + g <= 35:
                _set(ctx, ARCADE + A_NORMAL + g, _get(ctx, ARCADE + A_NORMAL + g) + rounds)
        exp = rounds * 10
    elif mode == 2:
        if score > _get(ctx, ARCADE + A_ENDLESS):
            _set(ctx, ARCADE + A_ENDLESS, score)
        bits = _get(ctx, ARCADE + A_ENDLESS_GIRLS)
        for g in girls:
            if 0 < g < 31:
                bits |= 1 << g
        _set(ctx, ARCADE + A_ENDLESS_GIRLS, bits)
        exp = score // 10
    if exp:
        _set(ctx, ARCADE + A_EXP, _get(ctx, ARCADE + A_EXP) + exp)
    return {'nAddExp': exp}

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
    if name == 'ArcadeGameEnterMainUI':
        out['tbUnlockGirlList'] = ARCADE_GIRLS
    elif name == 'ArcadeGameSettlement':
        out.update(_arcade_settlement(ctx, a))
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
