"""Seven Days (the new-player 7-day board, activity 5): client Activity/SevenDay.lua.
Days unlock one per day at 04:00 (activity attribute pos 1 = days unlocked, group 50 sid act*10+3); each day lists
activity quests (activity/seven_day/seven_day_achievements; group 7, counted by quests.py). Their rewards include
the activity's points (item 4,1,1,1 = cash 5, attribute 1/11); point rewards (seven_day_awards) are claimed once
each (pos 2 = claimed bits, sid act*10+4). pos 3 (sid act*10+5) keeps the day the counter last moved.
"""
from . import gamedata, rewards
from .handlers import rpc

GID = 50

def _sid(act, pos):
    return act * 10 + pos + 2

def acts():
    return {int(r['ActId']) for r in gamedata.table('activity/seven_day/seven_day_info') if r.get('ActId')}

def days(act):
    return {int(r['DayId']): [int(i) for i in r.get('AchieveId') or []]
            for r in gamedata.table('activity/seven_day/seven_day_achievements') if r.get('ActId') == act}

def quest_ids():
    return {i for a in acts() for ids in days(a).values() for i in ids}

def _set(ctx, sid, v):
    ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v); ctx.dirty = True

def _points(ctx, act):
    row = next((r for r in gamedata.table('activity/activities') if r.get('Id') == act), {})
    cash = (row.get('CashID') or [0])[0]
    return ctx.account.get_attr(rewards.CURRENCY_GROUP, cash * 2 + 1) if cash else 0

def on_login(ctx):
    from . import quests
    today = quests.period_keys()[0] & 0xffffffff
    for act in acts():
        n, last = ctx.account.get_attr(GID, _sid(act, 1)), ctx.account.get_attr(GID, _sid(act, 3))
        if last == today and n:
            continue
        if n < len(days(act)):
            _set(ctx, _sid(act, 1), n + 1)
        _set(ctx, _sid(act, 3), today)

def _claim_quest(ctx, act, qid):
    from . import quests
    unlocked = ctx.account.get_attr(GID, _sid(act, 1))
    if not any(qid in ids for d, ids in days(act).items() if d <= unlocked):
        return None
    row = next((r for r in gamedata.table('achievement/activity_quest') if r.get('ID') == qid), None)
    return quests._claim(ctx, quests.G_QUEST, qid, row) if row else None

def _claim_index(ctx, act, idx):
    row = next((r for r in gamedata.table('activity/seven_day/seven_day_awards')
                if r.get('ActId') == act and r.get('AwardId') == idx), None)
    bits = ctx.account.get_attr(GID, _sid(act, 2))
    if not row or bits >> idx & 1 or _points(ctx, act) < int(row.get('NeedPoint') or 0):
        return None
    x = row.get('ItemAward') or []
    got = [x[:5]] if len(x) >= 5 and rewards.grant(ctx, x[:4], x[4]) else []
    _set(ctx, _sid(act, 2), bits | 1 << idx)
    return got

@rpc('Seven_day_getAchievementAward')
def get_achievement(ctx, a):
    a = a or {}
    act, qid = int(a.get('actId') or 0), int(a.get('achievementId') or 0)
    ctx.reply_api = 'GetAchievementAwardRsp_SevenDay'
    _claim_quest(ctx, act, qid)
    return {'achievementId': qid, 'actId': act, 'index': a.get('index')}

@rpc('Seven_day_getIndexAward')
def get_index(ctx, a):
    a = a or {}
    act, idx = int(a.get('actId') or 0), int(a.get('index') or 0)
    ctx.reply_api = 'GetIndexAwardRsp_SevenDay'
    _claim_index(ctx, act, idx)
    return {'actId': act, 'index': idx}

@rpc('Seven_day_getAllRewardCanGet')
def get_all(ctx, a):
    ctx.reply_api = 'GetAllAwardRsp_SevenDay'
    out = []
    for act in acts():
        for d, ids in sorted(days(act).items()):
            for qid in ids:
                got = _claim_quest(ctx, act, qid)
                if got:
                    out.append(got)
        for r in gamedata.table('activity/seven_day/seven_day_awards'):
            if r.get('ActId') == act:
                got = _claim_index(ctx, act, int(r.get('AwardId') or 0))
                if got:
                    out.append(got)
    return out
