"""Rogue3D lottery seasons (server_10_season Type 1, UMG/Rogue/umg_rogue_gacha.lua): the season's pools (PoolList,
server_13_seasonpool) are drawn with tickets (PoolTicket [[times, [cash, cost]], ...]). Attribute group 124:
1100 + (pool - 1) * 10 + position = times that prize was drawn (Counts limits it, -1 = no limit), 1011 tickets earned
today (DaliyDropLimit), 1049 day of that count (server only). Finished season runs drop one SeasonDrop item per room
reached, up to the daily limit."""
import random
from . import gamedata, rewards
from .handlers import rpc

GID, POOL, TODAY, DAY = 124, 1100, 1011, 1049

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    v = int(v) & 0xffffffff
    if _get(ctx, sid) != v:
        ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v); ctx.dirty = True

def _season():
    from .rogue3d import season
    return season() or {}

def _today():
    from . import quests
    return quests.period_keys()[0] & 0x7fffffff

@rpc('Rogue3D_GetSeasonLotteryAward')
def draw(ctx, a):
    a = a or {}
    s = _season()
    pools, idx, times = s.get('PoolList') or [], int(a.get('nIndex') or 0), int(a.get('nTimes') or 1)
    if s.get('Type') != 1 or not 1 <= idx <= len(pools):
        return {'sErr': 'rogue3.other_poolOrderTip'}
    ticket = next((t for t in s.get('PoolTicket') or [] if t[0] == times), None)
    if not ticket:
        return {'sErr': 'tip.BadParam'}
    cid, cost = int(ticket[1][0]), int(ticket[1][1])
    have = ctx.account.get_attr(rewards.CURRENCY_GROUP, cid * 2 + 1)
    if have < cost:
        return {'sErr': 'rogue3.massage_poolCoinLack'}
    pid = int(pools[idx - 1])
    rows = [r for r in gamedata.table('dlc/rogue3d/server_13_seasonpool') if r.get('PoolId') == pid]
    got = []
    for _ in range(times):
        left = [r for r in rows if int(r.get('Counts') or -1) < 0 or _get(ctx, POOL + (pid - 1) * 10 + int(r['Position'])) < int(r['Counts'])]
        if not left:
            break
        r = random.choices(left, weights=[max(1, int(x.get('Weight') or 0)) for x in left])[0]
        sid = POOL + (pid - 1) * 10 + int(r['Position'])
        _set(ctx, sid, _get(ctx, sid) + 1)
        it = r.get('Item') or []
        if len(it) >= 5 and rewards.grant(ctx, it[:4], it[4]):
            got.append(list(it[:5]))
    if got:
        ctx.account.set_attr(rewards.CURRENCY_GROUP, cid * 2 + 1, have - cost); ctx.sync.attr(rewards.CURRENCY_GROUP, cid * 2 + 1, have - cost)
        ctx.dirty = True
    return {'tbAwardList': got, 'nIndex': idx}

def season_drops(ctx, rooms):
    s = _season()
    item, limit = s.get('SeasonDrop'), int(s.get('DaliyDropLimit') or 0)
    if s.get('Type') != 1 or not item or not rooms:
        return []
    if _get(ctx, DAY) != _today():
        _set(ctx, DAY, _today()); _set(ctx, TODAY, 0)
    n = max(0, min(int(rooms), limit - _get(ctx, TODAY)))
    if n and rewards.grant(ctx, item[:4], n):
        _set(ctx, TODAY, _get(ctx, TODAY) + n)
        return [list(item[:4]) + [n]]
    return []
