"""Climb Tower (event 33): client DLC/ClimbTower/ClimbTower.lua + Launch/Classes/ClimbTowerBattleLogic.lua.

Attribute group 174: sid 1 season (dlc/climb_tower/climbtower_season, set at login while open), 10+id-1 star reward
claimed (climbtower_reward: TargetNum stars). Each battle (climbtower_battle) plays a level of climbtower_level;
its stars and clears are the usual level attributes (21 stars | bit 8 first clear, 22 clears) like story stages.
"""
import random
from . import gamedata, rewards
from .handlers import rpc, GID_LEVEL, GID_PASS
from .features import open_row

GID, S_ACT, S_AWARD = 174, 1, 10

def on_login(ctx):
    row = open_row('dlc/climb_tower/climbtower_season', 'OpenTime', 'CloseTime')
    act = int(row['ID']) if row else 0
    if ctx.account.get_attr(GID, S_ACT) != act:
        ctx.account.set_attr(GID, S_ACT, act); ctx.dirty = True

def _battle(bid):
    return gamedata.by_id('dlc/climb_tower/climbtower_battle').get(bid) or {}

@rpc('ClimbTower_EnterLevel')
def enter(ctx, a):
    seed = random.randint(1, 99999)
    ctx.session['climb'] = {'id': int((a or {}).get('nId') or 0), 'seed': seed}
    return {'nSeed': seed}

@rpc('ClimbTower_LevelSettlement')
def settlement(ctx, a):
    a = a or {}
    ctx.session.pop('climb', None)
    if not a.get('bSuccess'):
        return {'tbAward': []}
    lid = int(_battle(int(a.get('nId') or 0)).get('Level') or 0)
    lv = gamedata.by_id('dlc/climb_tower/climbtower_level').get(lid)
    if not lv:
        return {'tbAward': []}
    acc, award = ctx.account, []
    if acc.get_attr(GID_PASS, lid) == 0:
        award = rewards.roll_and_grant(ctx, lv.get('FirstDropID'), 1, random.Random())
    passes = acc.get_attr(GID_PASS, lid) + 1
    acc.set_attr(GID_PASS, lid, passes); ctx.sync.attr(GID_PASS, lid, passes)
    flags = acc.get_attr(GID_LEVEL, lid) | (int(a.get('nStar') or 0) & 0xff) | 1 << 8
    acc.set_attr(GID_LEVEL, lid, flags); ctx.sync.attr(GID_LEVEL, lid, flags)
    ctx.dirty = True
    from . import quests
    quests.event(ctx, 14); quests.event(ctx, 2, 1, ('lvl', lid))
    return {'tbAward': award}

def _stars(ctx):
    season = gamedata.by_id('dlc/climb_tower/climbtower_season').get(ctx.account.get_attr(GID, S_ACT)) or {}
    total = 0
    for bid in season.get('Battles') or []:
        lid = int(_battle(bid).get('Level') or 0)
        total += bin(ctx.account.get_attr(GID_LEVEL, lid) & 0xff).count('1')
    return total

@rpc('ClimbTower_Award')
def award(ctx, a):
    rows, stars, got = gamedata.by_id('dlc/climb_tower/climbtower_reward'), _stars(ctx), []
    for rid in (a or {}).get('tbList') or []:
        r, sid = rows.get(int(rid)), S_AWARD + int(rid) - 1
        if not r or stars < int(r.get('TargetNum') or 0) or ctx.account.get_attr(GID, sid):
            continue
        rw = r.get('Reward') or []
        for x in ([rw] if rw and not isinstance(rw[0], list) else rw):
            if rewards.grant(ctx, x[:4], x[4]):
                got.append(x[:5])
        ctx.account.set_attr(GID, sid, 1); ctx.sync.attr(GID, sid, 1); ctx.dirty = True
    return {'tbAward': got}
