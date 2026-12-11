"""In-game currency shops (client Script/Shop/Shop.lua, tables shop/shop_tab and shop/goods).

Saved state (string attributes, group 1 = ShopLogic.GID):
  sid = shopId            -> {"shopid", "version", "listversion", "refreshnum", "displaynum", "refreshtime", "tbgoods": [{"goodsid", "discountindex"}]}
  sid = 1000 + goodsId    -> {"buynum": n}
Event shops: dlc/dlc_shop (tabs) + dlc/dlc_goods (goods); their open dates come from the client table (the chosen
event's shops are re-dated by the event pak, tools/build_event_pak.py). Replaying an event makes its goods earnable
again: an event good's count from before the event was chosen (events.since(); purchase time "t", none for official
purchases) is cleared, whatever its limit. Goods in config unlimited_goods never sell out: their count stays 0.
Prices: Price1/Price2 = [g,d,p,l,n] (an item) or [moneyType, n] (currency: attribute group 1, sid = type*2+1).
"""
import json, random, time
from . import clock, config, gamedata, rewards
from .handlers import rpc

GID = 1
GOODS_START = 1000
FAR_FUTURE = 4102444800   # 2100-01-01

def _all_goods():
    """Regular shops (shop/goods) and event shops (dlc/dlc_goods): same layout, separate ids."""
    return gamedata.table('shop/goods') + gamedata.table('dlc/dlc_goods')

def _goods_of(shop_id):
    return [g for g in _all_goods() if g.get('ShopId') == shop_id]

def _goods(goods_id):
    return next((g for g in _all_goods() if g.get('GoodsId') == goods_id), None)

def _event_good(goods_id):
    return any(g.get('GoodsId') == goods_id for g in gamedata.table('dlc/dlc_goods'))

def _tab(shop_id):
    return next((t for t in gamedata.table('shop/shop_tab') + gamedata.table('dlc/dlc_shop') if t.get('ShopId') == shop_id), None)

def _parse_ts(v):
    """'[202109010000]' / 202109010000 -> unix seconds (game time zone, clock.parse)"""
    return clock.parse(v)

def _roll_list(shop_id):
    """Every fixed item, plus a weighted pick of random ("Weight") items up to the shop's Columns."""
    goods = _goods_of(shop_id)
    tab = _tab(shop_id) or {}
    cols = int(tab.get('Columns') or 0)
    if not cols or len(goods) <= cols:
        return [{'goodsid': g['GoodsId'], 'discountindex': 0} for g in goods]
    fixed = [g for g in goods if g.get('PosIndex') or not g.get('Weight')]
    pool = [g for g in goods if g not in fixed]
    slots = max(0, cols - len(fixed))
    picked = []
    while pool and len(picked) < slots:
        g = random.choices(pool, weights=[p['Weight'] for p in pool])[0]
        picked.append(g); pool.remove(g)
    return [{'goodsid': g['GoodsId'], 'discountindex': 0} for g in fixed + picked]

def _shop_data(ctx, shop_id, refresh=False):
    raw = ctx.account.get_str_attr(GID, shop_id)
    data = json.loads(raw) if raw else None
    if data is None or refresh or not data.get('tbgoods'):
        old = data or {}
        data = {'shopid': shop_id, 'version': old.get('version', 1), 'listversion': old.get('listversion', 0) + (1 if refresh else 0),
                'refreshnum': old.get('refreshnum', 0) + (1 if refresh else 0), 'displaynum': 0,
                'refreshtime': clock.now(), 'tbgoods': _roll_list(shop_id)}
        s = json.dumps(data, separators=(',', ':'))
        ctx.account.set_str_attr(GID, shop_id, s); ctx.sync.str_attr(GID, shop_id, s)
        ctx.dirty = True
    return data

def _have(ctx, price):
    if len(price) >= 5:
        it = ctx.account.find_stack(*price[:4])
        return int(it.get('Count', 0)) if it else 0
    if price[0] == 4:
        return rewards.vigor(ctx)
    if price[0] == 1:
        return ctx.account.premium()
    return ctx.account.get_attr(rewards.CURRENCY_GROUP, price[0] * 2 + 1)

def _pay(ctx, price, n):
    if len(price) >= 5:
        return rewards.take(ctx, price[:4], n)
    if price[0] == 4:
        return rewards.spend_vigor(ctx, n)
    if price[0] == 1:
        return rewards.spend_premium(ctx, n)
    sid = price[0] * 2 + 1
    have = ctx.account.get_attr(rewards.CURRENCY_GROUP, sid)
    if have < n:
        return False
    ctx.account.set_attr(rewards.CURRENCY_GROUP, sid, have - n); ctx.sync.attr(rewards.CURRENCY_GROUP, sid, have - n)
    return True

@rpc('ShopLogic_GetOpenTime')
def get_open_time(ctx, a):
    # Lua reads this with pairs() against numeric shop ids, so it must be a JSON array indexed by shop id
    tabs = gamedata.table('shop/shop_tab')
    top = max((t['ShopId'] for t in tabs), default=0)
    out = [None] * top
    for t in tabs:
        out[t['ShopId'] - 1] = {'nBegin': _parse_ts(t.get('Begin', 0)), 'nEnd': FAR_FUTURE}
    return out

@rpc('ShopLogic_GetGoodsList')
def get_goods_list(ctx, a):
    sid = int(a.get('nShopId') or 0)
    restock(ctx)
    data = _shop_data(ctx, sid)
    return {'shopId': sid, 'goodsList': data['tbgoods']}

@rpc('ShopLogic_UpdateShop')
def update_shop(ctx, a):
    """A paid refresh of a shop's goods. The client only routes the reply as ShopLogic_GetGoodsList (it closes the
    connection spinner there); a refused refresh sends the unchanged list."""
    ctx.reply_api = 'ShopLogic_GetGoodsList'
    sid = int(a.get('nShopId') or 0)
    tab = _tab(sid) or {}
    data = _shop_data(ctx, sid)
    fees = tab.get('RefreshFee') or []
    n = int(data.get('refreshnum', 0))
    if tab.get('RefreshLimits') and n >= int(tab['RefreshLimits']):
        return {'shopId': sid, 'goodsList': data['tbgoods']}
    if n < len(fees) and tab.get('MoneyType') and not _pay(ctx, [int(tab['MoneyType']), fees[n]], fees[n]):
        return {'shopId': sid, 'goodsList': data['tbgoods']}
    data = _shop_data(ctx, sid, refresh=True)
    return {'shopId': sid, 'goodsList': data['tbgoods']}

# ---------- restocks: limits per day / week / month (goods LimitType 1 / 2 / 3), from 04:00 local time ----------
def period(limit_type, now=None):
    """The current day / week / month number for a limit type (None for limits that never reset)."""
    t = clock.dt((now or clock.now()) - 4 * 3600)
    lt = int(limit_type or 0)
    return {1: t.date().toordinal(), 2: t.date().toordinal() - t.weekday(), 3: t.year * 12 + t.month}.get(lt)

def _unlimited(goods_id):
    try:
        return int(goods_id) in {int(x) for x in config.get('unlimited_goods') or []}
    except (TypeError, ValueError):
        return False

def restock(ctx, gid=None):
    """Clear the purchase counts of goods whose day/week/month has passed (one goods id, or all bought ones)."""
    acc = ctx.account
    keys = [GOODS_START + gid] if gid else [int(k) & 0xffff for k in acc.p.get('StrAttrs', {})
                                             if int(k) >> 16 == GID and int(k) & 0xffff >= GOODS_START]
    for sid in keys:
        g = _goods(sid - GOODS_START)
        raw = acc.get_str_attr(GID, sid)
        if not g or not raw:
            continue
        gd = json.loads(raw); now_p = period(g.get('LimitType'))
        if gd.get('buynum') and _unlimited(sid - GOODS_START):
            gd['buynum'] = 0
            s = json.dumps(gd, separators=(',', ':'))
            acc.set_str_attr(GID, sid, s); ctx.sync.str_attr(GID, sid, s); ctx.dirty = True
            continue
        from . import events
        since = events.since()
        if since and gd.get('buynum') and int(gd.get('t') or 0) < since and _event_good(sid - GOODS_START):
            gd['buynum'], gd['p'], gd['t'] = 0, now_p, clock.now()
            s = json.dumps(gd, separators=(',', ':'))
            acc.set_str_attr(GID, sid, s); ctx.sync.str_attr(GID, sid, s); ctx.dirty = True
            continue
        if now_p is None or gd.get('p') == now_p:
            continue
        if 'p' not in gd:                                   # bought before restocks existed: counts from today
            gd['p'] = now_p
        elif gd.get('buynum'):
            gd['buynum'], gd['p'] = 0, now_p
        else:
            continue
        s = json.dumps(gd, separators=(',', ':'))
        acc.set_str_attr(GID, sid, s); ctx.sync.str_attr(GID, sid, s); ctx.dirty = True

@rpc('ShopLogic_BuyGoods')
def buy_goods(ctx, a):
    gid, count = int(a.get('nGoodsId') or 0), max(1, min(99, int(a.get('nCount') or 1)))
    g = _goods(gid)
    if not g:
        return {'sErr': 'ui.TxtNotOpen'}
    restock(ctx, gid)
    raw = ctx.account.get_str_attr(GID, GOODS_START + gid)
    gd = json.loads(raw) if raw else {'buynum': 0}
    lim = g.get('LimitNum')
    if g.get('LimitType') and lim not in (None, -1) and not _unlimited(gid) and gd.get('buynum', 0) + count > int(lim):
        return {'sErr': 'ui.TxtLimitBuy'}
    prices = [p for p in (g.get('Price1'), g.get('Price2')) if p]
    if g.get('Calculation') == 1 and len(prices) == 2:          # pay with one of two currencies
        prices = [prices[1]] if int(a.get('nBuyMode') or 1) == 2 else [prices[0]]
    for p in prices:
        if _have(ctx, p) < p[-1] * count:
            return {'sErr': 'tip.NotEnoughItem'}
    for p in prices:
        _pay(ctx, p, p[-1] * count)
    item = g.get('GDPLN') or []
    if len(item) >= 5:
        rewards.grant(ctx, item[:4], item[4] * count)
    gd['buynum'] = 0 if _unlimited(gid) else gd.get('buynum', 0) + count
    gd['p'] = period(g.get('LimitType'))
    gd['t'] = clock.now()
    s = json.dumps(gd, separators=(',', ':'))
    ctx.account.set_str_attr(GID, GOODS_START + gid, s); ctx.sync.str_attr(GID, GOODS_START + gid, s)
    ctx.dirty = True
    from . import quests
    quests.event(ctx, 8, count)                                 # "buy anything in a shop"
    quests.event(ctx, 128, count, (10, g.get('ShopId')))
    return {'tbGoods': [*item[:4], (item[4] if len(item) > 4 else 1) * count]}
