"""In-game mall (client Script/Purchase/IBShop.lua, table purchase/ibgoods_oversea for the global client).

IBLogic_BuyGoods {nType, nGoodsId, nCount, nIndex}: nIndex 1/2 picks the price column (Cost / Cost2).
A price is [moneyType, amount]. moneyType 100 is real money (currency packs); offline there is no payment, so
those are refused. Everything else, including all outfits (Type 5, priced in Money = money type 1), is bought
with in-game currency and can therefore be earned by playing.
Purchase counts: attribute group 26 (IBLogic.BuyGroupId) [goodsId].
The monthly card (goods Type 2) is opened at once: its box gives the card (rewards.py, monthly card) and its Gold.
Bundles (box items whose others-template UseMode is 1, e.g. an outfit with its weapon skin) open as soon as they are
bought, as the official server did: the client shows the box's contents and then the "new outfit" card, which stays
blank while the outfit is not in the bag. open_auto_boxes opens any such box still held (bought before this fix); an outfit or add-on in it that is already
owned (bought again on its own while the box sat unopened) is left out and its own purchase refunded.
IBLogic_ShoppingCart [cmd, ...] buys each cart entry the same way (price column 2, else 1) and replies the list of
{nGoodsId, tbGoods} bought.
"""
from . import gamedata, items, rewards
from .account import unpack_gdpl
from .handlers import rpc

BUY_GROUP = 26
RED_GROUP = 113      # IBLogic.RedGroupId: 1 once the player has seen an outfit's "new" marker
MONEY_RMB = 100
TYPE_MONTH = 2

def _open_now(ctx, g, n):
    tpl = gamedata.by_id_gdpl('item/templates/suplies').get(tuple(g)) or {}
    rows = [r for r in gamedata.table('item/box') if r.get('Index') == tpl.get('Param1')] if tpl.get('LuaType') == 'itembox' else []
    if not rows:
        rewards.grant(ctx, g, n)
        return [[*g, n]]
    got = []
    for r in rows:
        x = r.get('GDPLN') or []
        if r.get('ObtainType') == 'Fix' and len(x) >= 5 and rewards.grant(ctx, x[:4], int(x[4]) * n):
            got.append([*x[:4], int(x[4]) * n])
    return got

def _auto_box(g):
    o = (rewards.others(tuple(g[:4])) or {}) if g and int(g[0]) == 4 else {}
    return o.get('LuaType') == 'itembox' and str(o.get('UseMode')) == '1'

def _owned_cosmetics(ctx, g):
    o = rewards.others(tuple(g[:4])) or {}
    rows = [r.get('GDPLN') or [] for r in gamedata.table('item/box') if r.get('Index') == o.get('Param1')]
    return {tuple(x[:4]) for x in rows if len(x) >= 4 and x[0] not in rewards.STACKABLE_GENRES
            and ctx.account.find_stack(*x[:4])}

def _refund(ctx, g):
    acc = ctx.account
    for row in gamedata.table('purchase/ibgoods_oversea'):
        item, gid = row.get('Item') or [], row.get('GoodsId')
        bought = acc.get_attr(BUY_GROUP, gid) if gid else 0
        price = _price(row, 2)
        if tuple(item[:4]) == tuple(g) and bought > 0 and price and int(price[0]) == 1:
            rewards.add_premium(ctx, int(price[1]))
            acc.set_attr(BUY_GROUP, gid, bought - 1); ctx.sync.attr(BUY_GROUP, gid, bought - 1)
            return int(price[1])
    return 0

def open_auto_boxes(ctx, only=None):
    got, refunded = [], 0
    for it in list(ctx.account.p['Items']):
        g = unpack_gdpl(it['Template'])
        if (only is None or tuple(g) == tuple(only)) and _auto_box(g) and int(it.get('Count', 1)) > 0:
            skip = _owned_cosmetics(ctx, g)
            refunded += sum(_refund(ctx, x) for x in skip)
            got += items.open_box(ctx, it, int(it.get('Count', 1)), None, skip) or []
    return got + ([[0, refunded]] if refunded else [])

def _ib_goods(goods_id):
    return next((g for g in gamedata.table('purchase/ibgoods_oversea') if g.get('GoodsId') == goods_id), None)

def _price(g, index):
    cols = ('Cost2', 'Cost') if index == 2 else ('Cost', 'Cost2')
    for c in cols:
        if g.get(c):
            return g[c]
    return None

@rpc('IBLogic_BuyGoods')
def ib_buy(ctx, a):
    acc = ctx.account
    gid, count = int(a.get('nGoodsId') or 0), max(1, int(a.get('nCount') or 1))
    g = _ib_goods(gid)
    if not g:
        return {'sErr': 'ui.TxtNotOpen'}
    price = _price(g, int(a.get('nIndex') or 1))
    if not price or price[0] == MONEY_RMB:
        return {'sErr': 'ui.TxtNotOpen'}     # real-money goods: no payment offline
    bought = acc.get_attr(BUY_GROUP, gid)
    if g.get('LimitType') and g.get('LimitTimes') and bought + count > int(g['LimitTimes']):
        return {'sErr': 'ui.TxtLimitBuy'}
    cost = int(price[1]) * count
    if int(price[0]) == 1:                    # Premium: the Player.Money map (see Account.premium)
        if not rewards.spend_premium(ctx, cost):
            return {'sErr': 'tip.gold_not_enough'}
    else:
        sid = int(price[0]) * 2 + 1
        have = acc.get_attr(rewards.CURRENCY_GROUP, sid)
        if have < cost:
            return {'sErr': 'tip.gold_not_enough'}
        acc.set_attr(rewards.CURRENCY_GROUP, sid, have - cost); ctx.sync.attr(rewards.CURRENCY_GROUP, sid, have - cost)
    item = g.get('Item') or []
    got = []
    if len(item) >= 5 and int(g.get('Type') or 0) == TYPE_MONTH:
        got = _open_now(ctx, item[:4], item[4] * count)
    elif len(item) >= 5:
        rewards.grant(ctx, item[:4], item[4] * count)
        got.append([*item[:4], item[4] * count])
        if _auto_box(item):
            open_auto_boxes(ctx, item[:4])
    acc.set_attr(BUY_GROUP, gid, bought + count); ctx.sync.attr(BUY_GROUP, gid, bought + count)
    ctx.dirty = True
    return {'tbGoods': got, 'nGoodsId': gid}

@rpc('IBLogic_GoodsRedDot')
def ib_red_dot(ctx, a):
    for gid in (a or {}).get('tbList') or []:
        gid = int(gid)
        if 0 < gid < 0x10000 and not ctx.account.get_attr(RED_GROUP, gid):
            ctx.account.set_attr(RED_GROUP, gid, 1); ctx.sync.attr(RED_GROUP, gid, 1)
            ctx.dirty = True
    return {}

@rpc('IBLogic_ShoppingCart')
def ib_cart(ctx, a):
    out = []
    for cmd in a if isinstance(a, list) else []:
        r = ib_buy(ctx, cmd or {})
        if r.get('sErr'):
            r = ib_buy(ctx, dict(cmd or {}, nIndex=1))
        if not r.get('sErr'):
            out.append(r)
    return out
