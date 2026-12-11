"""Rogue3D journey seasons (server_10_season Type 2, client DLC/Rogue3D/Rogue3DAdventure.lua, UMG/Rogue): a map of nodes
(journey_map) joined by paths (journey_line) per period. Attribute group 124: 2001 + node // 8 node state (4 bits at
(node % 8) * 4: 2 = visited), 2101 + line // 8 path state (same layout, 1 = open), 2201 + item journey items (door keys),
2304 + key - 31 keys dropped so far (capped at the period's MaxKeyDrop). String attributes 56/3 trial characters and
56/6 buffs met on the map (JSON lists).
Opening a path costs its UnlockCondition keys (cash 31-37). Visiting a node gives its Reward, its DoorUnlockItem, its
trial character (TrialID) or buff (BuffID). Season runs drop keys: each team member listed in key_source drops each of
its KeyProducts once per finished run. Shop nodes swap keys (Rouge3D_ConvertJourneyKey) or turn a master key (cash 40)
into any key (Rouge3D_ExchangeJourneyKey)."""
import json
from . import clock, gamedata, rewards
from .handlers import rpc

GID, STR_GID = 124, 56
NODE, LINE, ITEM, KEYDROP = 2001, 2101, 2201, 2304
KEY_FIRST, KEY_LAST, MASTER = 31, 37, 40
STR_TRIAL, STR_BUFF = 3, 6
VISITED = 2

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    v = int(v) & 0xffffffff
    if _get(ctx, sid) != v:
        ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v); ctx.dirty = True

def _nib(ctx, base, i):
    return _get(ctx, base + i // 8) >> ((i % 8) * 4) & 0xf

def _set_nib(ctx, base, i, v):
    sid, sh = base + i // 8, (i % 8) * 4
    _set(ctx, sid, _get(ctx, sid) & ~(0xf << sh) | (v & 0xf) << sh)

def _node(pid, nid):
    return next((r for r in gamedata.table('dlc/rogue3d/journey_map') if r.get('PeriodsID') == pid and r.get('ID') == nid), None)

def _line(pid, lid):
    return next((r for r in gamedata.table('dlc/rogue3d/journey_line') if r.get('PeriodsID') == pid and r.get('ID') == lid), None)

def _cash(ctx, cid):
    return ctx.account.get_attr(rewards.CURRENCY_GROUP, int(cid) * 2 + 1)

def _add_cash(ctx, cid, n):
    sid = int(cid) * 2 + 1
    v = max(0, _cash(ctx, cid) + int(n))
    ctx.account.set_attr(rewards.CURRENCY_GROUP, sid, v); ctx.sync.attr(rewards.CURRENCY_GROUP, sid, v); ctx.dirty = True

def _append(ctx, sid, v):
    try:
        cur = json.loads(ctx.account.get_str_attr(STR_GID, sid) or '[]')
    except ValueError:
        cur = []
    cur = cur if isinstance(cur, list) else []
    if v not in cur:
        cur.append(v)
        s = json.dumps(cur, separators=(',', ':'))
        ctx.account.set_str_attr(STR_GID, sid, s); ctx.sync.str_attr(STR_GID, sid, s); ctx.dirty = True

@rpc('Rogue3D_VisitJourneyNode')
def visit(ctx, a):
    a = a or {}
    pid, nid = int(a.get('nPeriodID') or 0), int(a.get('nNodeID') or 0)
    n = _node(pid, nid)
    if not n:
        return {'sErr': 'tip.BadParam'}
    if _nib(ctx, NODE, nid) >= VISITED:
        return {'sErr': 'tip.star_award_geted'}
    if n.get('EventType') != 1 and not any(_nib(ctx, LINE, int(l)) for l in n.get('Line') or []):
        return {'sErr': 'rogue3.massage_journeyRoadLock'}
    if any(_get(ctx, ITEM + int(i)) < 1 for i in n.get('UnlockCondition') or []):
        return {'sErr': 'rogue3.massage_journeyRoadLock'}
    _set_nib(ctx, NODE, nid, VISITED)
    out = {'nNodeID': nid, 'nPeriodID': pid}
    r = n.get('Reward')
    if r and len(r) >= 5 and rewards.grant(ctx, r[:4], r[4]):
        out['Award'] = [list(r[:5])]
    d = n.get('DoorUnlockItem')
    if d:
        _set(ctx, ITEM + int(d[0]), min(100, _get(ctx, ITEM + int(d[0])) + int(d[1] if len(d) > 1 else 1)))
        out['tbDoorUnlockItem'] = list(d[:2])
    if n.get('TrialID'):
        _append(ctx, STR_TRIAL, int(n['TrialID']))
    if n.get('BuffID'):
        _append(ctx, STR_BUFF, int(n['BuffID']))
        out['nBuffID'] = int(n['BuffID'])
    return out

@rpc('Rogue3D_UnlockJourneyLine')
def unlock_line(ctx, a):
    a = a or {}
    pid, lid = int(a.get('nPeriodID') or 0), int(a.get('nLineID') or 0)
    ln = _line(pid, lid)
    if not ln or _nib(ctx, LINE, lid):
        return {'sErr': 'tip.BadParam'}
    nodes = [r for r in gamedata.table('dlc/rogue3d/journey_map') if r.get('PeriodsID') == pid and lid in (r.get('Line') or [])]
    if not any(_nib(ctx, NODE, int(r['ID'])) >= VISITED for r in nodes):
        return {'sErr': 'rogue3.massage_journeyRoadLock'}
    cost = [c for c in ln.get('UnlockCondition') or [] if isinstance(c, list) and len(c) > 1]
    if any(_cash(ctx, c[0]) < int(c[1]) for c in cost):
        return {'sErr': 'rogue3.massage_KeyExchangeNotEnough'}
    for c in cost:
        _add_cash(ctx, c[0], -int(c[1]))
    _set_nib(ctx, LINE, lid, 1)
    return {'nLineID': lid, 'nPeriodID': pid}

@rpc('Rouge3D_ConvertJourneyKey')
def convert_key(ctx, a):
    a = a or {}
    src, dst = [int(x) for x in a.get('tbFromCashID') or []], int(a.get('nTargetCashID') or 0)
    if not src or not KEY_FIRST <= dst <= KEY_LAST or any(not KEY_FIRST <= s <= KEY_LAST for s in src):
        return {'sErr': 'tip.BadParam'}
    need = {}
    for s in src:
        need[s] = need.get(s, 0) + 1
    if any(_cash(ctx, s) < k for s, k in need.items()):
        return {'sErr': 'rogue3.massage_KeyExchangeNotEnough'}
    for s, k in need.items():
        _add_cash(ctx, s, -k)
    _add_cash(ctx, dst, 1)
    return {'nNodeID': a.get('nNodeID'), 'nTargetCashID': dst, 'nNum': 1}

@rpc('Rouge3D_ExchangeJourneyKey')
def exchange_key(ctx, a):
    a = a or {}
    dst = int(a.get('nTargetCashID') or 0)
    if not KEY_FIRST <= dst <= KEY_LAST or _cash(ctx, MASTER) < 1:
        return {'sErr': 'rogue3.massage_KeyExchangeNotEnough'}
    _add_cash(ctx, MASTER, -1)
    _add_cash(ctx, dst, 1)
    return {'nNodeID': a.get('nNodeID'), 'nTargetCashID': dst, 'nNum': 1}

def _open_period():
    now = clock.now()
    rows = [r for r in gamedata.table('dlc/rogue3d/journey_periods')
            if clock.parse(r.get('OpenTime')) and clock.parse(r.get('OpenTime')) <= now < clock.parse(r.get('CloseTime'))]
    return max(rows, key=lambda r: r['PeriodsID']) if rows else None

def key_drops(ctx, members):
    p = _open_period()
    if not p:
        return []
    cap, got = int(p.get('MaxKeyDrop') or 0), []
    for m in members or []:
        if not isinstance(m, list) or len(m) < 4:
            continue
        row = next((r for r in gamedata.table('dlc/rogue3d/key_source') if (r.get('RoleID') or [])[:4] == m[:4]), None)
        for k in ('KeyProduct1', 'KeyProduct2', 'KeyProduct3'):
            item = (row or {}).get(k)
            if not item:
                continue
            o = next((x for x in gamedata.table('item/templates/others') if [x.get('Genre'), x.get('Detail'), x.get('Particular'), x.get('Level')] == item[:4]), {})
            cid = int(o.get('Param1') or 0)
            if KEY_FIRST <= cid <= KEY_LAST and _get(ctx, KEYDROP + cid - KEY_FIRST) < cap and rewards.grant(ctx, item[:4], 1):
                _set(ctx, KEYDROP + cid - KEY_FIRST, _get(ctx, KEYDROP + cid - KEY_FIRST) + 1)
                got.append(list(item[:4]) + [1])
    return got
