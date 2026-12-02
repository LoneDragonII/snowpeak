"""Event 3 Element tower (element.py) on a temporary copy of an account file: open check with the daily refill, a
stage clear through Chapter_DealLevelSettlement, the shop's unlock chain, harvest and the lottery.
usage: python tests/test_element.py <account.json>
"""
import os, shutil, sys, tempfile
os.environ['SNOWPEAK_DATA'] = tempfile.mkdtemp()
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from snowpeak.handlers import HANDLERS, GID_PASS
from snowpeak import element, gamedata
from snowpeak.account import Account, Sync
tmp = os.path.join(tempfile.mkdtemp(), 'acc.json'); shutil.copy(sys.argv[1], tmp)
acc = Account.load(tmp)
fails = 0
def check(c, m):
    global fails
    print(('PASS ' if c else 'FAIL ') + m); fails += 0 if c else 1
SESSION = {}
class Ctx:
    def __init__(self): self.account, self.session, self.sync, self.lineups, self.dirty, self.reply_api = acc, SESSION, Sync(), [], False, None
def call(api, a=None):
    c = Ctx(); return c, HANDLERS[api](c, a)

row = gamedata.table('dlc/element/activities')[0]
element.period = lambda: row
acc.set_attr(element.GID, element.S_DAY, 0)
for cid in (element.TICKET, element.DRAW):
    element.set_cash(Ctx(), cid, 0)
_, o = call('ElementLogic_CheckOpenAct')
check(o['bOpen'] and o['nID'] == row['ID'], f'open check: {o}')
check(element.cash(Ctx(), element.TICKET) == min(row['TicketMax'], row['TicketDaily']) and
      element.cash(Ctx(), element.DRAW) == min(row['DrawMax'], row['DrawDaily']) and
      acc.get_attr(element.GID, element.S_HARVEST) == row['HarvestDaily'], 'daily tickets, draws and harvests handed out')
t0 = element.cash(Ctx(), element.TICKET)
call('ElementLogic_CheckOpenAct')
check(element.cash(Ctx(), element.TICKET) == t0, 'no second refill the same day')

lid = row['Level'][0][1][0]
acc.set_attr(GID_PASS, lid, 0)
_, e = call('ElementLogic_EnterLevel', {'nID': lid, 'nTeamID': 1})
_, s = call('Chapter_DealLevelSettlement', {'sCmd': 'ElementLogic_LevelSettlement', 'tbParam': {'nID': lid, 'nStar': 7}})
check(e.get('nSeed') and acc.get_attr(GID_PASS, lid) == 1 and len(s['tbParam']) == 3, f'stage {lid} cleared: {s["tbParam"][0]}')
check(element.cash(Ctx(), element.TICKET) == max(0, t0 - 1), 'a clear costs a ticket')

goods = gamedata.table('dlc/element/goods')
first = next(g for g in goods if g.get('Origin'))
locked = next((g for g in goods if not g.get('Origin') and first['ID'] not in (g.get('LinkNode') or [])), None)
for c in first.get('NeedCash') or []:
    element.set_cash(Ctx(), int(c[0]), int(c[1]) * 10)
acc.set_str_attr(element.STR, element.STR_BOUGHT, '')
_, b = call('ElementLogic_BuyGoods', {'nGoodsID': first['ID']})
_, b2 = call('ElementLogic_BuyGoods', {'nGoodsID': first['ID']})
check(b == {'nGoodsID': first['ID']} and 'sError' in b2, f'shop: node {first["ID"]} bought once')
if locked:
    _, b3 = call('ElementLogic_BuyGoods', {'nGoodsID': locked['ID']})
    check('sError' in b3, f'shop: node {locked["ID"]} still locked')

_, h = call('ElementLogic_Harvest')
check(isinstance(h.get('tbRewards'), list) and acc.get_attr(element.GID, element.S_HARVEST) == row['HarvestDaily'] - 1, f'harvest: {h}')
acc.set_str_attr(element.STR, element.STR_DRAWN, '')
element.set_cash(Ctx(), element.DRAW, 2)
_, d1 = call('ElementLogic_LotteryDraw')
_, d2 = call('ElementLogic_LotteryDraw')
_, d3 = call('ElementLogic_LotteryDraw')
check(d1.get('nDrawID') and d2.get('nDrawID') and d1['nDrawID'] != d2['nDrawID'] and 'sError' in d3, f'lottery: {d1}, {d2}, then out of tickets')
print('ALL PASS' if not fails else f'{fails} FAILED')
sys.exit(1 if fails else 0)
