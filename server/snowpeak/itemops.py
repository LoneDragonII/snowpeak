"""Bag and wardrobe actions: lock, read marks, recycling (Item/Recycle.lua), outfit forms and parts, weapon skins,
random outfits (Item/Fashion.lua, Item/WeaponSkin.lua; slot numbers after MikuSB, MIT); expired items are removed
for their recycle value (Item_Expiration, was answered by a recording before)."""
import json
from . import gamedata, rewards
from .handlers import rpc
from . import growth

FLAG_USE, FLAG_LOCK, FLAG_READ = 1, 2, 4
SLOT_SKIN, SLOT_WEAPON_SKIN, SLOT_SKIN_TYPE = 5, 6, 11
FASHION_GID, FASHION_RANDOM = 58, 2

def _flag(ctx, it, bit, on):
    it['Flag'] = int(it.get('Flag') or 0) | bit if on else int(it.get('Flag') or 0) & ~bit
    ctx.sync.item(it); ctx.dirty = True

@rpc('Item_SetLock')
def set_lock(ctx, a):
    a = a or {}
    it = ctx.account.item(int(a.get('ItemId') or 0))
    if it:
        _flag(ctx, it, FLAG_LOCK, bool(a.get('Lock')))
    return {}

@rpc('Item_CleanRed')
def clean_red(ctx, a):
    for iid in a if isinstance(a, list) else []:
        it = ctx.account.item(int(iid or 0))
        if it:
            _flag(ctx, it, FLAG_READ, True)
    return {}

@rpc('Item_SetReadFlag')
def set_read(ctx, a):
    a = a or {}
    it = ctx.account.item(int(a.get('ItemId') or 0))
    if it:
        _flag(ctx, it, FLAG_READ, bool(a.get('bReaded')))
    return {}

def _recycle_row(it):
    g = growth.gdpl(it)
    table = {2: 'item/templates/weapon', 3: 'item/templates/support_card', 4: 'item/templates/others',
             5: 'item/templates/suplies', 18: 'item/templates/monster_card'}.get(g[0])
    row = growth.template(table, g) if table else None
    return next((r for r in gamedata.table('item/recycle') if r.get('ID') == (row or {}).get('RecycleID')), None), row

def _level_exp(genre, color, lvl):
    return sum(growth.need_exp(genre, color, l) for l in range(1, max(1, lvl)))

def recycle_rewards(it):
    cfg, row = _recycle_row(it)
    if not cfg:
        return []
    out = []
    for r in cfg.get('RecycleReward') or []:
        if len(r) == 2:
            out.append(('cash', int(r[0]), int(r[1])))
        elif len(r) >= 5:
            out.append(('item', tuple(r[:4]), int(r[4])))
    g = growth.gdpl(it)
    if g[0] in (2, 3) and cfg.get('RecycleRatio'):
        e = growth.enh(it)
        exp = (int(cfg.get('RecycleBase') or 0) + _level_exp(g[0], int((row or {}).get('Color') or 3), int(e.get('Level') or 1))
               + int(e.get('Exp') or 0)) * float(cfg['RecycleRatio'])
        sups = sorted([r for r in gamedata.table('item/templates/suplies') if r['Genre'] == 5 and r['Detail'] == g[0]
                       and int(r.get('ProvideExp') or 0) > 0 and not r.get('Close')], key=lambda r: -int(r['ProvideExp']))
        for s in sups:
            n = int(exp // int(s['ProvideExp']))
            if n > 0:
                exp -= n * int(s['ProvideExp'])
                out.append(('item', (s['Genre'], s['Detail'], s['Particular'], s['Level']), n))
    return out

@rpc('Item_Recycle')
def recycle(ctx, a):
    got = []
    for iid in (a or {}).get('tbItems') or []:
        it = ctx.account.item(int(iid if not isinstance(iid, list) else iid[0]))
        if not it or int(it.get('Flag') or 0) & (FLAG_USE | FLAG_LOCK):
            continue
        rw = recycle_rewards(it)
        growth.consume(ctx, it, int(it.get('Count') or 1))
        if growth.gdpl(it)[0] == 18:
            from . import vircapture
            vircapture._set(ctx, vircapture.S_BAG, max(0, vircapture._get(ctx, vircapture.S_BAG) - 1))
        for kind, what, n in rw:
            if kind == 'cash':
                sid = what * 2 + 1
                v = ctx.account.get_attr(rewards.CURRENCY_GROUP, sid) + n
                ctx.account.set_attr(rewards.CURRENCY_GROUP, sid, v); ctx.sync.attr(rewards.CURRENCY_GROUP, sid, v)
                got.append([what, n])
            elif rewards.grant(ctx, what, n):
                got.append(list(what) + [n])
    return {'tbAward': got}

def _skin(ctx, iid):
    it = ctx.account.item(int(iid or 0))
    return it if it and growth.gdpl(it)[0] == 7 else None

@rpc('GirlSkin_ChangeSkinType')
def skin_type(ctx, a):
    a = a or {}
    t = min(max(0, int(a.get('nType') or 0)), 1)
    it = _skin(ctx, a.get('nSkinId'))
    if it:
        ctx.account.set_slot(it, SLOT_SKIN_TYPE, t); ctx.sync.item(it); ctx.dirty = True
    return {'nType': t, 'nSkinId': a.get('nSkinId')}

@rpc('GirlSkin_ChangeSkinType2')
def skin_type2(ctx, a):
    skin_type(ctx, a)
    ctx.reply_api = False
    return None

@rpc('GirlSkinParts_Update')
def skin_parts(ctx, a):
    a = a or {}
    it = _skin(ctx, a.get('nSkinId'))
    if not it:
        return {'sErr': 'error.BadParam'}
    for pid in a.get('tbPartsID') or []:
        part = ctx.account.item(int(pid or 0))
        if part:
            ctx.account.set_slot(it, growth.gdpl(part)[1], part['Id'])
    ctx.sync.item(it); ctx.dirty = True
    return {}

@rpc('GirlWeaponSkin_Change')
def weapon_skin(ctx, a):
    a = a or {}
    card = ctx.account.item(int(a.get('nCardId') or 0))
    sid = int(a.get('nSkinId') or 0)
    if not card or (sid and not ctx.account.item(sid)):
        return '"error.BadParam"'
    ctx.account.set_slot(card, SLOT_WEAPON_SKIN, sid); ctx.sync.item(card); ctx.dirty = True
    return None

@rpc('GirlSkin_RandomChange')
def random_change(ctx, a):
    """Random outfits for the day: remember the real ones (string attribute 58/2) and wear the picks."""
    a = a or {}
    acc = ctx.account
    try:
        saved = json.loads(acc.get_str_attr(FASHION_GID, FASHION_RANDOM) or '{}') or {}
    except ValueError:
        saved = {}
    for cid, sid in zip(a.get('tbCardId') or [], a.get('tbId') or []):
        card, skin = acc.item(int(cid or 0)), acc.item(int(sid or 0))
        if card and skin:
            saved.setdefault(str(card['Id']), acc.slot(card, SLOT_SKIN))
            acc.set_slot(card, SLOT_SKIN, skin['Id']); ctx.sync.item(card)
    s = json.dumps(saved, separators=(',', ':'))
    acc.set_str_attr(FASHION_GID, FASHION_RANDOM, s); ctx.sync.str_attr(FASHION_GID, FASHION_RANDOM, s); ctx.dirty = True
    return {}

@rpc('GirlSkin_ResetRandomChange')
def reset_random(ctx, a):
    acc = ctx.account
    try:
        saved = json.loads(acc.get_str_attr(FASHION_GID, FASHION_RANDOM) or '{}') or {}
    except ValueError:
        saved = {}
    for cid, sid in saved.items():
        card = acc.item(int(cid))
        if card:
            acc.set_slot(card, SLOT_SKIN, int(sid)); ctx.sync.item(card)
    acc.set_str_attr(FASHION_GID, FASHION_RANDOM, ''); ctx.sync.str_attr(FASHION_GID, FASHION_RANDOM, ''); ctx.dirty = True
    return {}

@rpc('ShopLogic_ConvertGirlPieces')
def convert_pieces(ctx, a):
    rates = {int(r['Color']): r.get('Item') or [] for r in gamedata.table('item/pieces_convert') if r.get('Color')}
    got = []
    for e in a if isinstance(a, list) else []:
        try:
            g = [int(x) for x in str((e or {}).get('sPieceGDPLN') or '').split('-')]
        except ValueError:
            continue
        if len(g) < 5 or g[4] <= 0 or growth.count_of(ctx, g[:4]) < g[4]:
            continue
        o = rewards.others(tuple(g[:4])) or growth.template('item/templates/suplies', tuple(g[:4])) or {}
        items = rates.get(int(o.get('Color') or 0))
        if not items:
            continue
        growth.take_all(ctx, [g[:5]])
        for x in items:
            if len(x) >= 5 and rewards.grant(ctx, x[:4], int(x[4]) * g[4]):
                got.append(list(x[:4]) + [int(x[4]) * g[4]])
    ctx.reply_api = False
    return None

@rpc('TokenBox_Use')
def token_box_use(ctx, a):
    from .items import consume
    total, cash = 0, 0
    for iid in (a or {}).get('tbList') or []:
        it = ctx.account.item(int(iid or 0))
        o = rewards.others(growth.gdpl(it)) if it else None
        if it and (o or {}).get('LuaType') == 'token_box' and int(it.get('Count', 1)) > 0:
            cash = int(o.get('Param1') or 0)
            total += int(o.get('Param2') or 1)
            consume(ctx, it, 1)
    if cash and total:
        sid = cash * 2 + 1
        v = ctx.account.get_attr(rewards.CURRENCY_GROUP, sid) + total
        ctx.account.set_attr(rewards.CURRENCY_GROUP, sid, v); ctx.sync.attr(rewards.CURRENCY_GROUP, sid, v)
    ctx.reply_api = False
    return None

def _console_row(kind, g):
    return next((r for r in gamedata.table(f'item/item_convert/{kind}') if (r.get('GDPL') or [])[:4] == list(g[:4])), None)

def _console_cash(ctx, row, n):
    c = row.get('cash_expend') or []
    if len(c) < 2 or not int(c[1]):
        return True
    sid = int(c[0]) * 2 + 1
    have, need = ctx.account.get_attr(rewards.CURRENCY_GROUP, sid), int(c[1]) * n
    if have < need:
        return False
    ctx.account.set_attr(rewards.CURRENCY_GROUP, sid, have - need); ctx.sync.attr(rewards.CURRENCY_GROUP, sid, have - need)
    return True

@rpc('ItemConsole_Decomposition')
def decompose(ctx, a):
    a = a or {}
    g, n = [int(x) for x in (a.get('gdpl') or [])][:4], int(a.get('nNum') or 0)
    row = _console_row('decomposition', g) if len(g) == 4 else None
    if not row or not 0 < n <= int(row.get('max_index') or 1) or growth.count_of(ctx, g) < n:
        return {'sErr': 'tip.material_not_enough'}
    if not _console_cash(ctx, row, n):
        return {'sErr': 'tip.gold_not_enough'}
    growth.take_all(ctx, [g + [n]])
    r = row.get('item_reward') or []
    award = [list(r[:4]) + [int(r[4]) * n]] if len(r) >= 5 and rewards.grant(ctx, r[:4], int(r[4]) * n) else []
    return {'award': award}

@rpc('ItemConsole_Synthesis')
def synthesize(ctx, a):
    a = a or {}
    g, n = [int(x) for x in (a.get('gdpl') or [])][:4], max(1, int(a.get('nNum') or 1))
    row = _console_row('synthesis', g) if len(g) == 4 else None
    cost = (row or {}).get('item_expend') or []
    if not row or len(cost) < 5 or n > int(row.get('max_index') or 1) or growth.count_of(ctx, cost[:4]) < int(cost[4]) * n:
        return {'sErr': 'tip.material_not_enough'}
    if not _console_cash(ctx, row, n):
        return {'sErr': 'tip.gold_not_enough'}
    growth.take_all(ctx, [list(cost[:4]) + [int(cost[4]) * n]])
    award = [g + [n]] if rewards.grant(ctx, g, n) else []
    return {'award': award}

@rpc('Item_Expiration')
def expire(ctx, a):
    got = {}
    for e in (a or {}).get('tbItems') or []:
        iid, n = (e[0], e[1] if len(e) > 1 else 1) if isinstance(e, list) else (e, 1)
        it = ctx.account.item(int(iid or 0))
        cfg, row = _recycle_row(it) if it else (None, None)
        if not it or not (row or {}).get('Expiration'):
            continue
        n = min(int(n or 1), int(it.get('Count') or 1))
        for kind, what, k in recycle_rewards(it):
            key = (kind, what)
            got[key] = got.get(key, 0) + k * n
        growth.consume(ctx, it, n)
    out = []
    for (kind, what), k in got.items():
        if kind == 'cash':
            sid = what * 2 + 1
            v = ctx.account.get_attr(rewards.CURRENCY_GROUP, sid) + k
            ctx.account.set_attr(rewards.CURRENCY_GROUP, sid, v); ctx.sync.attr(rewards.CURRENCY_GROUP, sid, v)
            out.append([what, k])
        elif rewards.grant(ctx, what, k):
            out.append(list(what) + [k])
    return out
