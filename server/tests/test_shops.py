"""Shop handler tests on a temporary copy of an account file.
usage: python -I tests/test_shops.py <account.json>
"""
import json, os, shutil, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from snowpeak.account import Account, Sync
from snowpeak.handlers import HANDLERS

tmp = os.path.join(tempfile.mkdtemp(), 'acc.json')
shutil.copy(sys.argv[1], tmp)
acc = Account.load(tmp)
fails = 0

class Ctx:
    def __init__(self):
        self.account, self.session, self.sync, self.lineups, self.dirty, self.reply_api = acc, {}, Sync(), [], False, None

def call(name, args):
    c = Ctx(); return c, HANDLERS[name](c, args)

def check(cond, msg):
    global fails
    print(('PASS ' if cond else 'FAIL ') + msg); fails += 0 if cond else 1

c, r = call('ShopLogic_GetOpenTime', None)
check(isinstance(r, list) and r[11] and r[11]['nEnd'] > r[11]['nBegin'], 'open times: array indexed by shop id, shop 12 open')
c, r = call('ShopLogic_GetGoodsList', {'nShopId': 12})
check(r['shopId'] == 12 and r['goodsList'], f'goods list for shop 12 ({len(r["goodsList"])} items, existing saved list kept)')

from snowpeak import shops
shops.restock(Ctx(), 1254)
silver_before = acc.get_attr(1, 7)
before = json.loads(acc.get_str_attr(1, 1000 + 1254) or '{"buynum":0}')['buynum']
c, r = call('ShopLogic_BuyGoods', {'nGoodsId': 1254, 'nCount': 1})
if 'sErr' in r:
    check(r['sErr'] == 'ui.TxtLimitBuy' and before >= 5, f'buy 1254 refused only because of its limit ({r})')
else:
    check(r['tbGoods'] == [5, 5, 1, 1, 1], f'buy 1254 returns the item ({r})')
    check(acc.get_attr(1, 7) == silver_before - 900, 'paid 900 Silver (money type 3)')
    check(json.loads(acc.get_str_attr(1, 2254))['buynum'] == before + 1, 'buy count saved')
    check(any(k == str(1 << 16 | 2254) for k in c.sync.custom_str), 'buy count synced to the client')

acc.set_str_attr(1, 1000 + 1825, '{"buynum":5}')
c, r = call('ShopLogic_GetGoodsList', {'nShopId': 18})
check(json.loads(acc.get_str_attr(1, 2825))['buynum'] == 0, 'unlimited goods 1825: an old sold-out count is cleared when the shop opens')
from snowpeak import rewards
rewards.grant(Ctx(), [5, 7, 1, 1], 2000)
for _ in range(3):
    c, r = call('ShopLogic_BuyGoods', {'nGoodsId': 1825, 'nCount': 5})
check('sErr' not in r and r['tbGoods'] == [5, 6, 2, 1, 5] and json.loads(acc.get_str_attr(1, 2825))['buynum'] == 0,
      f'unlimited goods 1825: bought 3 x 5, never sold out ({r})')
c, r = call('ShopLogic_BuyGoods', {'nGoodsId': 1301, 'nCount': 1000000})
check(r.get('sErr'), 'cannot buy without enough currency')

# mall: an outfit priced in Money (type 1) and a real-money pack
from snowpeak import gamedata
ib = gamedata.table('purchase/ibgoods_oversea')
outfit = next(g for g in ib if (g.get('Item') or [0])[0] == 7 and (g.get('Cost2') or [0])[0] == 1)
pack = next(g for g in ib if (g.get('Cost') or [0])[0] == 100)
acc.set_premium(1000)   # give the test copy 1000 Money
c, r = call('IBLogic_BuyGoods', {'nType': 5, 'nGoodsId': outfit['GoodsId'], 'nCount': 1, 'nIndex': 2})
check(r.get('tbGoods') and r['tbGoods'][0][0] == 7, f'outfit {outfit["Item"]} bought with in-game Money ({r})')
check(acc.premium() == 1000 - outfit['Cost2'][1], 'Money deducted')
from snowpeak import rewards
ex = rewards.skin_extras(outfit['Item'][:4])
check(all(acc.find_stack(*e) for e in ex), f'outfit extras granted too (interactive mode, weapon skin, profile): {ex}')
check(c.sync.money == {acc.money_key(): acc.premium()}, f'new balance synced in the Money map ({c.sync.money})')
from snowpeak import pb
check(pb.decode(c.sync.encode(), pb.NTF_SYNC_PLAYER).get('Money') == c.sync.money, 'Money map survives NtfSyncPlayer encoding')
check('65539' not in c.sync.custom, 'nothing written to the old attribute 1/3')
c, r = call('IBLogic_GoodsRedDot', {'tbList': [outfit['GoodsId']]})
check(acc.get_attr(113, outfit['GoodsId']) == 1 and r == {}, 'mall "new" marker cleared (attr 113)')
c, r = call('IBLogic_BuyGoods', {'nType': 1, 'nGoodsId': pack['GoodsId'], 'nCount': 1, 'nIndex': 1})
check(r.get('sErr'), 'real-money pack refused offline')
outfits = [g for g in ib if (g.get('Item') or [0])[0] == 7 and (g.get('Cost2') or [0])[0] == 1 and g is not outfit and not acc.get_attr(26, g['GoodsId'])][:2]
acc.set_premium(100000)
c, r = call('IBLogic_ShoppingCart', [{'nType': 5, 'nGoodsId': g['GoodsId'], 'nCount': 1, 'nIndex': 2} for g in outfits] + [{'nType': 1, 'nGoodsId': pack['GoodsId'], 'nCount': 1, 'nIndex': 2}])
check(len(r) == 2 and all(x['tbGoods'] for x in r), f'shopping cart: 2 outfits bought, real-money pack skipped ({r}, {[g["GoodsId"] for g in outfits]})')
print('FAILED' if fails else 'ALL PASSED (mall)', fails)
sys.exit(1 if fails else 0)
