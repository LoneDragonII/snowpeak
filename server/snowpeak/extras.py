"""Daily stamina supply (Activity/VigourSupply.lua, attribute group 105: 0 next reset, 1 claimed bits), make-up
sign-ins (Activity/Sign.lua: activity CashID / CustomData[1] per day), tower event chapter rewards
(Challenge/TowerEvent/TowerEvent.lua, attribute group 13: per chapter 4 bits per reward)."""
import datetime, time
from . import clock, gamedata, rewards
from .handlers import rpc, GID_PASS

SUPPLY_GID = 105
TOWER_EVENT_GID = 13

def _next_reset(now):
    t = clock.dt(now)
    r = t.replace(hour=4, minute=0, second=0, microsecond=0)
    if r <= t:
        r += datetime.timedelta(days=1)
    return int(r.timestamp())

def _supply_refresh(ctx):
    now = int(clock.now())
    acc = ctx.account
    if now >= acc.get_attr(SUPPLY_GID, 0):
        acc.set_attr(SUPPLY_GID, 1, 0); ctx.sync.attr(SUPPLY_GID, 1, 0)
        acc.set_attr(SUPPLY_GID, 0, _next_reset(now)); ctx.sync.attr(SUPPLY_GID, 0, _next_reset(now))
        ctx.dirty = True

@rpc('VigourSupply_CheckRefresh')
def supply_check(ctx, a):
    _supply_refresh(ctx)
    return {}

def _in_window(row, now):
    t = clock.dt(now)
    hm = t.hour * 100 + t.minute
    lo, hi = (int(str(row.get(k) or '0').strip('[]') or 0) for k in ('TimeStart', 'TimeEnd'))
    return lo <= hm <= hi

@rpc('VigourSupply_ReceiveVigour')
def supply_receive(ctx, a):
    _supply_refresh(ctx)
    nid = int((a or {}).get('nId') or 0)
    row = next((r for r in gamedata.table('activity/vigour_supply/vigour_supply') if r.get('Id') == nid), None)
    acc = ctx.account
    if not row or acc.get_attr(SUPPLY_GID, 1) >> nid & 1 or not _in_window(row, clock.now()):
        return []
    n = int(row.get('VigourNum') or 0)
    rewards.set_vigor(ctx, rewards.vigor(ctx) + n)
    v = acc.get_attr(SUPPLY_GID, 1) | 1 << nid
    acc.set_attr(SUPPLY_GID, 1, v); ctx.sync.attr(SUPPLY_GID, 1, v); ctx.dirty = True
    return [4, n]

@rpc('Activity_ReSign')
def resign(ctx, a):
    from . import activities
    a = a or {}
    aid = int(a.get('nId') or 0)
    row = activities.activity(aid) or {}
    cash = int((row.get('CashID') or [0])[0])
    cost = int((row.get('CustomData') or [1])[0] or 1) if not isinstance((row.get('CustomData') or [1])[0], list) else 1
    for kind in ('short', 'day'):
        table = activities.sign_rewards(aid, kind)
        if not table:
            continue
        day = activities._get(ctx, aid, activities.POS_CLAIMED) + 1
        sid = cash * 2 + 1
        if day not in table or not cash or ctx.account.get_attr(rewards.CURRENCY_GROUP, sid) < cost:
            return {'nId': aid, 'tbRewards': []}
        v = ctx.account.get_attr(rewards.CURRENCY_GROUP, sid) - cost
        ctx.account.set_attr(rewards.CURRENCY_GROUP, sid, v); ctx.sync.attr(rewards.CURRENCY_GROUP, sid, v)
        got = [list(r[:5]) for r in table[day] if len(r) >= 5 and rewards.grant(ctx, r[:4], r[4])]
        activities._set(ctx, aid, activities.POS_CLAIMED, day)
        return {'nId': aid, 'tbRewards': got}
    return {'nId': aid, 'tbRewards': []}

@rpc('Activity_MarkTip')
def mark_tip(ctx, a):
    a = a or {}
    g, s = int(a.get('nGId') or 0), int(a.get('nSubId') or 0)
    if g and s >= 0:
        ctx.account.set_attr(g, s, 1); ctx.sync.attr(g, s, 1); ctx.dirty = True
    return {}

@rpc('TowerEventLogic_GetReward')
def tower_event_reward(ctx, a):
    a = a or {}
    cid, group = int(a.get('nChapterID') or 0), a.get('nGroup')
    conf = next((r for r in gamedata.table('challenge/tower_event/award') if r.get('ChapterID') == cid), None)
    chapter = next((r for r in gamedata.table('challenge/tower_event/chapter') if r.get('ID') == cid), None)
    if not conf or not chapter:
        return {'tbRewards': []}
    passed = sum(1 for l in chapter.get('Level') or [] if ctx.account.get_attr(GID_PASS, int(l)))
    acc, got = ctx.account, []
    for g in ([int(group)] if group is not None else [1, 2, 3]):
        v = acc.get_attr(TOWER_EVENT_GID, cid)
        if 1 <= g <= 3 and passed >= int(conf.get(f'LevelCount{g}') or 99) and not v >> (g * 4) & 0xf:
            acc.set_attr(TOWER_EVENT_GID, cid, v | 1 << (g * 4)); ctx.sync.attr(TOWER_EVENT_GID, cid, v | 1 << (g * 4))
            got += [x[:5] for x in conf.get(f'Award{g}') or [] if isinstance(x, list) and rewards.grant(ctx, x[:4], x[4])]
    ctx.dirty = True
    return {'tbRewards': got}
