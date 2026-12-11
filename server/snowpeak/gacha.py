"""Gacha: pulls on the game's own banners, with the official rates, pity and guarantees from the tables, and the
"choose your character" pick-up banner (tools/build_gacha_pak.py adds banner 1000 listing every 5-star character).

Client: Script/Gacha/Gacha.lua. Tables: gacha/gacha (banners), gacha/pool/<name> (Rarity, GDPL, Weight, UPTag),
gacha/probability (weights per rarity out of 10000).
Banner fields used: Pool, Probability, ProtectNum [hard pity, [[pool, rarity]...]], UpNum [n, [featured pool, rarity]],
ProtectProAdd [after N, [rarity, +weight per pull], ...] (soft pity), TenProAdd [after N, [rarity, +weight], ...]
(4-star guarantee), ProtectTag (pity shared by banners with the same tag), CastOne / CastTen (ticket cost), PickUp.
Saved state (attribute group 5, Gacha.GID): sid 1 total pulls, 2 today's pulls; per pity family at
20000 + ProtectTag*10 (or 10 + bannerID*10 without a tag) + 1 pulls since the top rarity, + 2 pulls since a 4-star or
better, + 3 guarantee (1 = 50/50, 2 = next top rarity is the featured one), + 7 pulls on this family.
Pick-up choice: string attribute 42 [banner] = JSON [select, select flag, picked sub-banner] (client S_UP_PICK_POOL = 3).
Chosen rate-up (banners with UpSelect, the standard ones 1 and 2): Gacha_UpSelect {nId, gdpl} stores one of the pools'
UPSelectTag entries as "select"; a top-rarity pull is then the chosen one half the time, always after a miss ("select
flag" 1 = the next one is guaranteed, the client shows 100% / 50%), always with ProtectType 1. The client will not pull
such a banner before something is chosen. Gacha_GetOpenTime answers without times (the client keeps its table's
PoolTime); Gacha_TogglePickUp echoes the banner.
The client never lets a made choice change (umg_gacha BtnChoose); for Snowpeak's banners (id >= OWN_BANNERS) the server
clears it at every login and after the featured item drops, so the player can choose again.
A duplicate character becomes its card's SameConvert items, a weapon or box brings its gacha/weapon_extra or
box_extra tokens; a new one comes with its default weapon and outfit.
Reply (captured official): {"tbAwards": [[g,d,p,l]...], "tbNew": [award index (1-based) of new characters],
"tbTrigger": [bool], "nId", "nBoxCount"}.
History: Player.GachaRecords {banner: [{nTime, nId, nOrder, tbGDPL}]} (last 200 per banner), served for ReqRecord
(op 25, "GACHA_<banner>") as RspRecord (op 26, repeated JSON strings) by gameserver.py.
Exchanges (official): Item_Exchange {tbGDPLN} buys tickets with the currency in item/exchange (Gold 160 each);
Cash_Exchange {nExhcangeCash, nCost, nExhcangTarget} turns Premium into Gold 1:1, and Gold into stamina (target 4) or
Silver (target 3) at the price of today's next purchase in cash/vigor_exchange or cash/silver_exchange (Times, Cost,
Vigor/Silver); attribute 70/1 and 70/2 count today's purchases (reset at 04:00, at login and before each purchase;
server-only Player key ExchangeDay holds the reset day).
"""
import json, random
from . import clock, gamedata, rewards
from .account import pack_gdpl
from .handlers import rpc

GID, SGID = 5, 42
SID_TOTAL, SID_DAILY = 1, 2
S_PICK = 2                       # 0-based index of the client's S_UP_PICK_POOL (3)
S_SELECT, S_SELECT_FLAG = 0, 1
OWN_BANNERS = 1000               # banners added by tools/build_gacha_pak.py
FLAG_USE = 1

def banner(bid):
    return gamedata.by_id('gacha/gacha').get(int(bid or 0))

def pool(name):
    try:
        return gamedata.table(f'gacha/pool/{name}')
    except Exception:
        return []

def _base_sid(b):
    tag = b.get('ProtectTag')
    return 20000 + int(tag) * 10 if tag not in (None, '') else 10 + int(b['ID']) * 10

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v)

def _str_state(ctx, bid):
    raw = ctx.account.get_str_attr(SGID, bid)
    try:
        st = json.loads(raw) if raw else []
    except ValueError:
        st = []
    return st if isinstance(st, list) else []

# ---------------- pick-up selection ----------------
@rpc('Gacha_PickUp')
def pick_up(ctx, a):
    a = a or {}
    b = banner(a.get('nId'))
    sub = int(a.get('nPickUp') or 0)
    if not b or not any(int(p[0]) == sub for p in b.get('PickUp') or []):
        return {'sErr': 'error.BadParam'}
    st = _str_state(ctx, b['ID'])
    while len(st) <= S_PICK:
        st.append(0)
    st[S_PICK] = sub
    s = json.dumps(st, separators=(',', ':'))
    ctx.account.set_str_attr(SGID, b['ID'], s); ctx.sync.str_attr(SGID, b['ID'], s)
    ctx.dirty = True
    return {'nId': b['ID'], 'nPickUp': sub}

def selectable(b):
    return [list(e['GDPL'][:4]) for p in b.get('Pool') or [] for e in pool(p) if int(e.get('UPSelectTag') or 0) == 1]

def _put_state(ctx, bid, st):
    s = json.dumps(st, separators=(',', ':'))
    ctx.account.set_str_attr(SGID, bid, s); ctx.sync.str_attr(SGID, bid, s); ctx.dirty = True

@rpc('Gacha_UpSelect')
def up_select(ctx, a):
    a = a or {}
    b = banner(a.get('nId'))
    g = [int(x) for x in (a.get('gdpl') or [])[:4]]
    if not b or not b.get('UpSelect') or g not in selectable(b):
        return {'sErr': 'error.BadParam'}
    st = _str_state(ctx, b['ID'])
    while len(st) <= S_PICK:
        st.append(0)
    st[S_SELECT] = g
    _put_state(ctx, b['ID'], st)
    return {'nId': b['ID']}

@rpc('Gacha_GetOpenTime')
def open_time(ctx, a):
    return {}

@rpc('Gacha_TogglePickUp')
def toggle_pick_up(ctx, a):
    return {'nId': int((a or {}).get('nId') or 0)}

def _chosen(ctx, b, e, rng):
    """A top-rarity pull on a banner with a chosen rate-up: the chosen one half the time, always after a miss."""
    st = _str_state(ctx, b['ID'])
    sel = st[S_SELECT] if st and isinstance(st[S_SELECT], list) else None
    if not sel:
        return e
    while len(st) <= S_PICK:
        st.append(0)
    sure = int(st[S_SELECT_FLAG] or 0) == 1 or int(b.get('ProtectType') or 0) == 1
    if sure or rng.random() < 0.5:
        st[S_SELECT_FLAG] = 0
        e = next((x for p in b.get('Pool') or [] for x in pool(p) if list(x['GDPL'][:4]) == sel), e)
    else:
        st[S_SELECT_FLAG] = 0 if list(e['GDPL'][:4]) == sel else 1
    _put_state(ctx, b['ID'], st)
    return e

def clear_pick(account, bid, sync=None):
    raw = account.get_str_attr(SGID, bid)
    try:
        st = json.loads(raw) if raw else []
    except ValueError:
        st = []
    if not isinstance(st, list) or len(st) <= S_PICK or not st[S_PICK]:
        return False
    st[S_PICK] = 0
    s = json.dumps(st, separators=(',', ':'))
    account.set_str_attr(SGID, bid, s)
    if sync is not None:
        sync.str_attr(SGID, bid, s)
    return True

def on_login(account):
    """Unlock the pick-up choice of Snowpeak's banners, so a new character/weapon can be chosen."""
    return [bid for bid, b in gamedata.by_id('gacha/gacha').items()
            if bid >= OWN_BANNERS and b.get('PickUp') and clear_pick(account, bid)]

def featured(b, e):
    up = b.get('UpNum') or []
    up_pool = up[1][0] if len(up) > 1 and isinstance(up[1], list) and up[1] else None
    return bool(up_pool) and any(x.get('GDPL') == e.get('GDPL') for x in pool(up_pool))

# ---------------- pulls ----------------
def _weights(b, item_count, ten_count):
    prob = gamedata.by_id('gacha/probability').get(int(b.get('Probability') or 0)) or {}
    w = {r: int(prob.get(f'Rarity{r}') or 0) for r in range(1, 7)}
    for key, counter in (('ProtectProAdd', item_count), ('TenProAdd', ten_count)):
        cfg = b.get(key) or []
        if len(cfg) >= 2 and counter + 1 > int(cfg[0]):
            steps = counter + 1 - int(cfg[0])
            for r, add in [x for x in cfg[1:] if isinstance(x, list) and len(x) == 2][:1]:
                moved = min(int(add) * steps, max(0, 10000 - w.get(r, 0)))
                w[r] = w.get(r, 0) + moved
                # take the weight from the lowest rarities first
                for low in sorted(w):
                    if low >= r or moved <= 0:
                        continue
                    take = min(w[low], moved); w[low] -= take; moved -= take
    return w

def _roll_rarity(w, rng):
    total = sum(v for v in w.values() if v > 0)
    x = rng.random() * total
    for r in sorted(w):
        if w[r] <= 0:
            continue
        x -= w[r]
        if x < 0:
            return r
    return max(r for r in w if w[r] > 0)

def _pick(entries, rng):
    total = sum(int(e.get('Weight') or 0) for e, _ in entries)
    x = rng.random() * total
    for e, src in entries:
        x -= int(e.get('Weight') or 0)
        if x < 0:
            return e, src
    return entries[-1]

def pull_once(b, state, rng):
    """One pull on banner b. state: {'item', 'ten', 'type'}; updated in place. Returns (pool entry, triggered)."""
    pools = b.get('Pool') or []
    entries = [(e, p) for p in pools for e in pool(p)]
    top = max((int(e.get('Rarity') or 0) for e, _ in entries), default=0)
    hard = int((b.get('ProtectNum') or [0])[0] or 0)
    up = b.get('UpNum') or []
    up_pool = up[1][0] if len(up) > 1 and isinstance(up[1], list) and up[1] else None
    if hard and state['item'] + 1 >= hard:
        rarity = top
    else:
        rarity = _roll_rarity(_weights(b, state['item'], state['ten']), rng)
        if state['ten'] + 1 >= 10 and rarity < 4 <= top:
            rarity = 4                                  # ten-pull guarantee: a 4-star or better every 10 pulls
    cands = [(e, p) for e, p in entries if int(e.get('Rarity') or 0) == rarity] or entries
    trigger = False
    if rarity == top and up_pool:
        if state['type'] == 2:
            cands = [(e, p) for e, p in cands if p == up_pool] or cands
            trigger = True
        e, src = _pick(cands, rng)
        state['type'] = 1 if src == up_pool else 2   # lost the 50/50: the next top rarity is guaranteed featured
    else:
        e, src = _pick(cands, rng)
    state['item'] = 0 if rarity == top else state['item'] + 1
    state['ten'] = 0 if rarity >= 4 else state['ten'] + 1
    return e, trigger

def _owned_card(acc, g):
    t = pack_gdpl(*g)
    return next((it for it in acc.p['Items'] if it['Template'] == t), None)

def give_character(ctx, g):
    """New character with its default weapon and outfit; a duplicate becomes its SameConvert items. True if new."""
    acc = ctx.account
    card = gamedata.by_id_gdpl('item/templates/card').get(tuple(g)) or {}
    if _owned_card(acc, g):
        for r in card.get('SameConvert') or []:
            rewards.grant(ctx, r[:4], r[4])
        return False
    c = acc.add_item(*g, count=1, enhance={'Level': 1, 'Break': 1})
    slots = {}
    w = card.get('DefaultWeaponGPDL')
    if w:
        wi = acc.add_item(*w[:4], count=1, enhance={'Level': 1}); wi['Flag'] = FLAG_USE | 4
        ctx.sync.item(wi); slots['4'] = wi['Id']
    skin = acc.find_stack(7, g[1], g[2], 1) or acc.add_item(7, g[1], g[2], 1)
    skin['Flag'] = int(skin.get('Flag', 0)) | FLAG_USE
    ctx.sync.item(skin); slots['5'] = skin['Id']
    rewards.grant_skin_extras(ctx, (7, g[1], g[2], 1))
    for p in card.get('profile') or []:
        if not acc.find_stack(*p[:4]):
            rewards.grant(ctx, p[:4], 1)
    c['Slots'] = slots
    ctx.sync.item(c)
    return True

def extra_tokens(g):
    """Tokens a pulled weapon (gacha/weapon_extra by its Color) or box (gacha/box_extra by GDPL) brings with it."""
    g = tuple(int(x) for x in g[:4])
    if g[0] == 2:
        color = int((gamedata.by_id_gdpl('item/templates/weapon').get(g) or {}).get('Color') or 0)
        rows = [r for r in gamedata.table('gacha/weapon_extra') if int(r.get('Color') or 0) == color]
    elif g[0] == 4:
        rows = [r for r in gamedata.table('gacha/box_extra') if tuple(r.get('GDPL') or ()) == g]
    else:
        return []
    return [x for r in rows for x in (r.get('Extra') or []) if len(x) >= 5]

def _cost_option(ctx, b, n):
    """The ticket the client would use: the last listed option the player can afford (Gacha.lua CheckCost)."""
    opts = (b.get('CastOne') if n == 1 else b.get('CastTen')) or []
    best = None
    for o in opts:
        it = ctx.account.find_stack(*o[:4])
        if it and int(it.get('Count', 0)) >= int(o[4]):
            best = o
    return best

@rpc('Gacha_Launch')
def launch(ctx, a):
    a = a or {}
    bid, n = int(a.get('nId') or 0), int(a.get('nTime') or 0)
    b = banner(bid)
    if not b or n not in (1, 10):
        return {'sErr': 'error.BadParam'}
    pull_b = b
    if b.get('PickUp'):
        sub = int((_str_state(ctx, bid) + [0, 0, 0])[S_PICK] or 0)
        if not any(int(p[0]) == sub for p in b['PickUp']):
            return {'sErr': 'error.BadParam'}
        pull_b = banner(sub)
        if not pull_b:
            return {'sErr': 'error.BadParam'}
    cost = _cost_option(ctx, pull_b, n)
    if not cost or not rewards.take(ctx, cost[:4], int(cost[4])):
        return {'sErr': 'tip.gacha_lackmoney'}
    base = _base_sid(pull_b)
    state = {'item': _get(ctx, base + 1), 'ten': _get(ctx, base + 2), 'type': max(1, _get(ctx, base + 3))}
    rng = random.Random()
    awards, new, trig = [], [], []
    got_featured = False
    top = max((int(x.get('Rarity') or 0) for p in pull_b.get('Pool') or [] for x in pool(p)), default=0)
    for _ in range(n):
        e, t = pull_once(pull_b, state, rng)
        if pull_b.get('UpSelect') and int(e.get('Rarity') or 0) == top:
            e = _chosen(ctx, pull_b, e, rng)
        got_featured |= pull_b is not b and featured(pull_b, e)
        g = list(e['GDPL'][:4])
        awards.append(g); trig.append(t)
        if g[0] == 1:
            if give_character(ctx, g):
                new.append(len(awards))
        else:
            rewards.grant(ctx, g, 1)
            for x in extra_tokens(g):
                rewards.grant(ctx, x[:4], int(x[4]))
    record(ctx.account, bid, awards)
    _set(ctx, base + 1, state['item']); _set(ctx, base + 2, state['ten']); _set(ctx, base + 3, state['type'])
    _set(ctx, base + 7, _get(ctx, base + 7) + n)
    _set(ctx, SID_TOTAL, _get(ctx, SID_TOTAL) + n); _set(ctx, SID_DAILY, _get(ctx, SID_DAILY) + n)
    if got_featured and bid >= OWN_BANNERS:
        clear_pick(ctx.account, bid, ctx.sync)          # got it: free to choose the next one
    ctx.dirty = True
    from . import quests
    quests.event(ctx, 128, n, (12, bid))                       # "perform N echoes"
    return {'tbAwards': awards, 'tbNew': new, 'tbTrigger': trig, 'nId': bid, 'nBoxCount': 0}

RECORD_KEEP = 200

def record(acc, bid, awards):
    import time as _t
    from . import clock
    now = int(clock.now())
    recs = acc.p.setdefault('GachaRecords', {}).setdefault(str(bid), [])
    for i, g in enumerate(awards, 1):
        recs.append({'nTime': now, 'nId': bid, 'nOrder': i, 'tbGDPL': list(g[:4])})
    del recs[:-RECORD_KEEP]

def records(acc, key):
    bid = key.split('_')[-1] if key.startswith('GACHA_') else ''
    return [json.dumps(r, separators=(',', ':')) for r in (acc.p.get('GachaRecords') or {}).get(bid, [])]

# ---------------- exchanges ----------------
@rpc('Item_Exchange')
def item_exchange(ctx, a):
    g = ((a or {}).get('tbGDPLN') or [])
    if len(g) < 5 or int(g[4]) <= 0:
        return {'sErr': 'error.BadParam'}
    row = next((r for r in gamedata.table('item/exchange') if [r.get('G'), r.get('D'), r.get('P'), r.get('L')] == list(g[:4])), None)
    cash = (row or {}).get('Cash') or []
    if len(cash) < 2:
        return {'sErr': 'error.BadParam'}
    sid, need = int(cash[0]) * 2 + 1, int(cash[1]) * int(g[4])
    if int(cash[0]) == 1:
        if not rewards.spend_premium(ctx, need):
            return {'sErr': 'tip.gacha_lackmoney'}
    else:
        have = ctx.account.get_attr(rewards.CURRENCY_GROUP, sid)
        if have < need:
            return {'sErr': 'tip.gacha_lackmoney'}
        ctx.account.set_attr(rewards.CURRENCY_GROUP, sid, have - need); ctx.sync.attr(rewards.CURRENCY_GROUP, sid, have - need)
    rewards.grant(ctx, g[:4], int(g[4]))
    ctx.dirty = True
    return None

EXCHANGE_GID = 70
EXCHANGES = {4: (1, 'cash/vigor_exchange', 'Vigor'), 3: (2, 'cash/silver_exchange', 'Silver')}
GOLD_SID, SILVER_SID = 5, 7

def _exchange_day():
    return clock.dt(clock.now() - 4 * 3600).strftime('%Y-%m-%d')

def exchange_refresh(ctx):
    acc = ctx.account
    day = _exchange_day()
    if acc.p.get('ExchangeDay') == day:
        return
    acc.p['ExchangeDay'] = day
    for sid, _, _ in EXCHANGES.values():
        if acc.get_attr(EXCHANGE_GID, sid):
            acc.set_attr(EXCHANGE_GID, sid, 0); ctx.sync.attr(EXCHANGE_GID, sid, 0)
    ctx.dirty = True

def _buy_with_gold(ctx, dst):
    sid, tbl, col = EXCHANGES[dst]
    exchange_refresh(ctx)
    acc = ctx.account
    times = acc.get_attr(EXCHANGE_GID, sid) + 1
    row = next((r for r in gamedata.table(tbl) if int(r.get('Times') or 0) == times), None)
    if not row:
        return {'sErr': 'tip.exchange_invaild'}
    cost, gain = int(row.get('Cost') or 0), int(row.get(col) or 0)
    have = acc.get_attr(rewards.CURRENCY_GROUP, GOLD_SID)
    if have < cost:
        return {'sErr': 'tip.cash_not_enough'}
    acc.set_attr(rewards.CURRENCY_GROUP, GOLD_SID, have - cost); ctx.sync.attr(rewards.CURRENCY_GROUP, GOLD_SID, have - cost)
    if dst == 4:
        rewards.set_vigor(ctx, rewards.vigor(ctx) + gain)
    else:
        v = acc.get_attr(rewards.CURRENCY_GROUP, SILVER_SID) + gain
        acc.set_attr(rewards.CURRENCY_GROUP, SILVER_SID, v); ctx.sync.attr(rewards.CURRENCY_GROUP, SILVER_SID, v)
    acc.set_attr(EXCHANGE_GID, sid, times); ctx.sync.attr(EXCHANGE_GID, sid, times)
    ctx.dirty = True
    return {'nCashType': dst, 'nCount': gain}

@rpc('Cash_Exchange')
def cash_exchange(ctx, a):
    a = a or {}
    src, dst, n = int(a.get('nExhcangeCash') or 0), int(a.get('nExhcangTarget') or 0), int(a.get('nCost') or 0)
    if dst in EXCHANGES and src in (2, 8):
        return _buy_with_gold(ctx, dst)
    if src != 1 or dst != 2 or n <= 0:
        return {'sErr': 'tip.exchange_invaild'}
    if not rewards.spend_premium(ctx, n):
        return {'sErr': 'tip.gold_not_enough'}
    sid = 2 * 2 + 1
    v = ctx.account.get_attr(rewards.CURRENCY_GROUP, sid) + n
    ctx.account.set_attr(rewards.CURRENCY_GROUP, sid, v); ctx.sync.attr(rewards.CURRENCY_GROUP, sid, v)
    ctx.dirty = True
    return {'nCashType': 2, 'nCount': n}
