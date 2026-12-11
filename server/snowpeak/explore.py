"""Open-world exploration missions and the explorer's handbook of events 2-4 (Challenge/DarkZone/ExploreMission.lua,
Handbook.lua; tables dlc/darkzone/activity/mission and handbook).

Missions: attribute group 98, sid = mission ID, value = progress << 1 | claimed. The client counts kills, finds and
talks itself and only asks the server to finish a mission (DarkZone_CompleteMission) and to pay it out
(DarkZone_GetMissionAward); offline a payout marks the mission complete as well, since the client checks progress
before it asks. The tracked mission is attribute group 16 sid 12 (DarkZone int data offset 1 + Ex_TrackingMission 11);
the commission refresh time sid 13.
Handbook: attribute group 108, sid 1 + index // 30, bit index % 30 = entry reward claimed; Handbook_GetAward pays the
entry's AwardItems once.
"""
from . import clock, gamedata, rewards
from .handlers import rpc

G_MISSION, G_ZONE, S_TRACK, S_ENTRUST_TIME, G_BOOK = 98, 16, 12, 13, 108

def _mission(mid):
    return next((r for r in gamedata.table('dlc/darkzone/activity/mission') if r.get('ID') == mid), None)

def _pay(ctx, items):
    got = []
    for x in items or []:
        if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4]):
            got.append(x[:5])
    return got

def _put(ctx, g, sid, v):
    v = int(v) & 0xffffffff
    if ctx.account.get_attr(g, sid) != v:
        ctx.account.set_attr(g, sid, v); ctx.sync.attr(g, sid, v); ctx.dirty = True

@rpc('DarkZone_CompleteMission')
def complete(ctx, a):
    m = _mission(int((a or {}).get('nId') or 0))
    if not m:
        return {'sErr': 'tip.not_open'}
    v = ctx.account.get_attr(G_MISSION, m['ID'])
    need = max(1, int(m.get('CheckValue') or 1))
    if v >> 1 < need:
        _put(ctx, G_MISSION, m['ID'], (need << 1) | (v & 1))
    return {'nId': m['ID']}

@rpc('DarkZone_GetMissionAward')
def award(ctx, a):
    m = _mission(int((a or {}).get('nId') or 0))
    if not m:
        return {'sErr': 'tip.not_open'}
    v = ctx.account.get_attr(G_MISSION, m['ID'])
    if v & 1:
        return {'sErr': 'tip.star_award_geted', 'nId': m['ID']}
    need = max(1, int(m.get('CheckValue') or 1))
    _put(ctx, G_MISSION, m['ID'], (max(need, v >> 1) << 1) | 1)
    if ctx.account.get_attr(G_ZONE, S_TRACK) == m['ID']:
        _put(ctx, G_ZONE, S_TRACK, 0)
    return {'nId': m['ID'], 'tbAwardList': _pay(ctx, m.get('Rewards'))}

@rpc('DarkZone_TrackingMission')
def track(ctx, a):
    a = a or {}
    mid = int(a.get('nId') or 0)
    _put(ctx, G_ZONE, S_TRACK, 0 if a.get('bClose') else mid)
    return {'nId': mid}

@rpc('DarkZone_RefreshMission')
def refresh(ctx, a):
    _put(ctx, G_ZONE, S_ENTRUST_TIME, clock.now())
    return {}

@rpc('Handbook_GetAward')
def handbook(ctx, a):
    idx = int((a or {}).get('nIndex') or 0)
    act = ctx.account.get_attr(G_ZONE, 1)
    rows = [r for r in gamedata.table('dlc/darkzone/activity/handbook') if int(r.get('Index') or 0) == idx]
    row = next((r for r in rows if r.get('ID') == act), rows[0] if rows else None)
    sid, bit = 1 + idx // 30, idx % 30
    flags = ctx.account.get_attr(G_BOOK, sid)
    if not row or flags >> bit & 1:
        return {'tbRewards': []}
    _put(ctx, G_BOOK, sid, flags | 1 << bit)
    return {'tbRewards': _pay(ctx, row.get('AwardItems'))}
