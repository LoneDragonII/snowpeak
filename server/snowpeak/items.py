"""Using items from the bag (client me:UseItem -> op 9 ReqUseItem {1 Id, 2 Count}, answered by op 10 RspUseItem).

The client keeps its "using item" loading screen up until a NtfScript fires Event.GetBoxItem, i.e. "Item_OpenBox"
or "VigorBox_Use" (Script/Item/Item.lua). Official reply for a stamina drink (captured):
NtfSyncPlayer {Core {2: vigor}} + NtfScript Item_OpenBox {"tbAward": [[4, 30]]} + RspUseItem (empty body).
Supported: vigor_box (stamina drinks, Param1 = stamina per item) and itembox (item/box Index Param1: Fix all,
Random one per Group by Weight, Prob each by Weight/10000, Select the chosen one). Anything else gets an empty award.
"""
from . import rewards
from .account import unpack_gdpl
from .handlers import rpc

REQ_USE_ITEM = {1: ('Id', 'u', None), 2: ('Count', 'u', None)}
VIGOR = 4                      # Cash.MoneyType_Vigour: the award tuple the client shows for stamina

def consume(ctx, it, n):
    """Remove n from item `it`; a stack that reaches 0 is deleted from the save (synced with Count 0)."""
    it['Count'] = int(it.get('Count', 1)) - n
    ctx.sync.item(dict(it))
    if it['Count'] <= 0:
        ctx.account.p['Items'].remove(it); ctx.account.items.pop(it['Id'], None)
    ctx.dirty = True

def _vigor_from(ctx, its_counts):
    """its_counts: [(item, n)], all vigor_box. Returns the total stamina added."""
    total = 0
    for it, n in its_counts:
        o = rewards.others(unpack_gdpl(it['Template'])) or {}
        total += int(o.get('Param1') or 0) * n
        consume(ctx, it, n)
    rewards.set_vigor(ctx, rewards.vigor(ctx) + total)
    return total

def use_item(ctx, iid, count):
    """Returns (reply api, result dict) for op 9."""
    it = ctx.account.item(iid)
    count = max(1, int(count or 1))
    if not it or int(it.get('Count', 1)) < count:
        return 'Item_OpenBox', {'tbAward': []}, f'item {iid} x{count}: not owned / not enough'
    g = unpack_gdpl(it['Template'])
    lt = (_template(g) or {}).get('LuaType') if g[0] in (4, 5) else None
    if lt == 'vigor_box':
        n = _vigor_from(ctx, [(it, count)])
        return 'Item_OpenBox', {'tbAward': [[VIGOR, n]]}, f'item {iid} {g} x{count}: +{n} stamina'
    if lt == 'itembox':
        got = open_box(ctx, it, count, None)
        if got is not None:
            return 'Item_OpenBox', {'tbAward': got}, f'item {iid} {g} x{count}: box opened'
    return 'Item_OpenBox', {'tbAward': []}, f'item {iid} {g} ({lt}) x{count}: not supported yet, nothing used'

def _template(g):
    from . import gamedata
    return rewards.others(g) if g[0] == 4 else gamedata.by_id_gdpl('item/templates/suplies').get(tuple(g))

def _give(ctx, x):
    g, n = [int(v) for v in x[:4]], int(x[4]) if len(x) > 4 else 1
    if g[0] == 1:
        from . import gacha
        for _ in range(n):
            gacha.give_character(ctx, tuple(g))
        return list(g) + [n]
    return list(g) + [n] if rewards.grant(ctx, g, n) else None

def open_box(ctx, it, count, select, skip=()):
    import random
    from . import gamedata
    o = _template(unpack_gdpl(it['Template'])) or {}
    rows = [r for r in gamedata.table('item/box') if r.get('Index') == o.get('Param1')]
    if not rows or int(it.get('Count', 1)) < count:
        return None
    sel = [r for r in rows if r.get('ObtainType') == 'Select']
    picks = []
    if sel:
        want = [tuple(s.get('tbGDPLN') or []) for s in select or [] if isinstance(s, dict)]
        chosen = [r for r in sel if tuple(r.get('GDPLN') or []) in want]
        if not chosen:
            return None
        picks = [list(r['GDPLN']) for r in chosen[:1]]
        picks = [p[:4] + [int(p[4]) * count] for p in picks]
    else:
        for _ in range(count):
            picks += [list(r['GDPLN']) for r in rows if r.get('ObtainType') == 'Fix']
            for grp in sorted({r.get('Group') for r in rows if r.get('ObtainType') == 'Random'}):
                opts = [r for r in rows if r.get('ObtainType') == 'Random' and r.get('Group') == grp]
                picks.append(list(random.choices(opts, weights=[max(1, int(r.get('Weight') or 1)) for r in opts])[0]['GDPLN']))
            for r in rows:
                if r.get('ObtainType') == 'Prob' and random.randint(1, 10000) <= int(r.get('Weight') or 0):
                    picks.append(list(r['GDPLN']))
    consume(ctx, it, count)
    out = [g for g in (_give(ctx, p) for p in picks if tuple(p[:4]) not in skip) if g]
    return out

@rpc('Item_OpenBox')
def open_box_call(ctx, a):
    a = a or {}
    it = ctx.account.item(int(a.get('Id') or 0))
    if not it:
        return {'tbAward': []}
    got = open_box(ctx, it, max(1, int(a.get('Count') or 1)), a.get('tbSelect'))
    return {'tbAward': got or []}

@rpc('VigorBox_Use')
def vigor_box_use(ctx, a):
    """Expiring stamina drinks: {tbList: [item id, ...]} (one id per unit, soonest expiry first)."""
    picked = []
    for iid in (a or {}).get('tbList') or []:
        it = ctx.account.item(iid)
        g = unpack_gdpl(it['Template']) if it else None
        if it and g[0] == 4 and (rewards.others(g) or {}).get('LuaType') == 'vigor_box' and int(it.get('Count', 1)) > 0:
            picked.append((it, 1))
    return {'tbAward': [[VIGOR, _vigor_from(ctx, picked)]]}
