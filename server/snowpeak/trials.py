"""Trial characters (Gacha Try: "try the new character" stages in events): client Activity/GachaTry.lua.
The first clear of each trial stage gives activity/gacha_try/try_girl Reward once; the claimed flags are bits
(girl index) of attribute (activity GroupId, 1). GacheTry_GetAlreadyPassedAward gives every cleared, unclaimed one.
"""
import random
from . import gamedata, rewards
from .handlers import rpc

def _act(act_id):
    return next((r for r in gamedata.table('activity/activities') if r.get('Id') == act_id), {})

def _girl(act_id, idx):
    conf = next((r for r in gamedata.table('activity/gacha_try/gacha_try') if r.get('ActId') == act_id), {})
    tries = conf.get('TryGirl') or []
    tid = tries[idx - 1] if 0 < idx <= len(tries) else None
    return gamedata.by_id('activity/gacha_try/try_girl').get(tid) if tid else None

def _claim(ctx, act_id, idx):
    g, girl = int(_act(act_id).get('GroupId') or 0), _girl(act_id, idx)
    if not g or not girl or ctx.account.get_attr(g, 1) >> idx & 1:
        return []
    got = [x[:5] for x in girl.get('Reward') or [] if rewards.grant(ctx, x[:4], x[4])]
    v = ctx.account.get_attr(g, 1) | 1 << idx
    ctx.account.set_attr(g, 1, v); ctx.sync.attr(g, 1, v); ctx.dirty = True
    return got

@rpc('GachaTry_EnterLevel')
def enter(ctx, a):
    a = a or {}
    ctx.session['try'] = (int(a.get('nActId') or 0), int(a.get('nGirlIdx') or 0))
    return {'nSeed': random.randint(1, 99999)}

@rpc('GachaTry_LevelSettlement')
def settlement(ctx, a):
    a = a or {}
    got = _claim(ctx, int(a.get('nActId') or 0), int(a.get('nGirlIdx') or 0))
    from . import quests
    quests.event(ctx, 14)
    return [got] if got else []

@rpc('GachaTry_LevelFail')
def fail(ctx, a):
    return {}

@rpc('GacheTry_GetAlreadyPassedAward')
def passed_award(ctx, a):
    act = int((a or {}).get('nActId') or 0)
    conf = next((r for r in gamedata.table('activity/gacha_try/gacha_try') if r.get('ActId') == act), {})
    out = [g for i in range(1, len(conf.get('TryGirl') or []) + 1) for g in [_claim(ctx, act, i)] if g]
    return {'nActId': act, 'tbAwardList': out}
