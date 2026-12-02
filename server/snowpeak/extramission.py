"""Extra missions (activities of Class extra_mission, UMG/Activity/Widgets/uw_activity_template22.lua): seven tasks, one
opening each day (CustomData[i] = [open time, rewards], CustomData[8] = rewards for finishing all, CustomData1 = the task
ids). Attribute group 60 [activity id]: bits 0-6 task opened, 16-22 task reward taken, 31 final reward taken; the task
ids sit in the activity's DIY data (group 50, activity * 10 + 2 + index). Replies go to Activity_UpdateActiveWidget
with sAPI set to the call's name."""
from . import clock, gamedata, rewards
from .handlers import rpc
from . import activities

GID, TASKS, SUM_BIT = 60, 7, 31

def quest_ids():
    now, out = clock.now(), set()
    for r in gamedata.table('activity/activities'):
        if r.get('Class') == 'extra_mission':
            a, b = clock.parse(r.get('StartTime')), clock.parse(r.get('EndTime'))
            if (not a or a <= now) and (not b or now < b):
                out |= {int(i) for i in r.get('CustomData1') or []}
    return out

def _flags(ctx, aid):
    return ctx.account.get_attr(GID, aid)

def _set_flags(ctx, aid, v):
    ctx.account.set_attr(GID, aid, v); ctx.sync.attr(GID, aid, v); ctx.dirty = True

def _done(ctx, qid):
    from . import quests
    q = {r['ID']: r for r in gamedata.table('achievement/activity_quest') if 'ID' in r}.get(int(qid))
    if not q:
        return False
    p, _ = quests.get(ctx.account, quests.G_QUEST, int(qid))
    return p >= int(q.get('CheckValue') or 1)

def _reply(ctx, api, aid, **kw):
    ctx.reply_api = 'Activity_UpdateActiveWidget'
    return dict(sAPI=api, nActivityId=aid, **kw)

def _grant(ctx, items):
    return [list(x[:5]) for x in items or [] if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4])]

@rpc('Extra_Mission_OpenTask')
def open_task(ctx, a):
    a = a or {}
    aid, i = int(a.get('nActivityId') or 0), int(a.get('nTaskIdx') or 0)
    row = activities.activity(aid) or {}
    data, ids = row.get('CustomData') or [], row.get('CustomData1') or []
    if row.get('Class') != 'extra_mission' or not 1 <= i <= min(TASKS, len(ids), len(data)):
        return _reply(ctx, 'Extra_Mission_OpenTask', aid, nTaskIdx=i, sErr='tip.BadParam')
    if clock.now() < (clock.parse(f'[{data[i - 1][0]}]') or 0):
        return _reply(ctx, 'Extra_Mission_OpenTask', aid, nTaskIdx=i, sErr='ui.TxtNotOpen')
    activities._set(ctx, aid, i + 2, int(ids[i - 1]))
    _set_flags(ctx, aid, _flags(ctx, aid) | 1 << (i - 1))
    return _reply(ctx, 'Extra_Mission_OpenTask', aid, nTaskIdx=i)

@rpc('Extra_Mission_GetTaskAward')
def task_award(ctx, a):
    a = a or {}
    aid, i = int(a.get('nActivityId') or 0), int(a.get('nTaskIdx') or 0)
    row = activities.activity(aid) or {}
    data, ids, f = row.get('CustomData') or [], row.get('CustomData1') or [], _flags(ctx, aid)
    if not 1 <= i <= min(TASKS, len(ids), len(data)) or not f >> (i - 1) & 1 or f >> (16 + i - 1) & 1 or not _done(ctx, ids[i - 1]):
        return _reply(ctx, 'Extra_Mission_GetTaskAward', aid, nTaskIdx=i, tbAwards=[])
    _set_flags(ctx, aid, f | 1 << (16 + i - 1))
    return _reply(ctx, 'Extra_Mission_GetTaskAward', aid, nTaskIdx=i, tbAwards=_grant(ctx, data[i - 1][1]))

@rpc('Extra_Mission_GetSumAward')
def sum_award(ctx, a):
    aid = int((a or {}).get('nActivityId') or 0)
    row = activities.activity(aid) or {}
    data, ids, f = row.get('CustomData') or [], row.get('CustomData1') or [], _flags(ctx, aid)
    ok = len(ids) >= TASKS and len(data) > TASKS and not f >> SUM_BIT & 1 and all(
        f >> i & 1 and _done(ctx, ids[i]) for i in range(TASKS))
    if not ok:
        return _reply(ctx, 'Extra_Mission_GetSumAward', aid, tbAwards=[])
    _set_flags(ctx, aid, f | 1 << SUM_BIT)
    return _reply(ctx, 'Extra_Mission_GetSumAward', aid, tbAwards=_grant(ctx, data[TASKS]))
