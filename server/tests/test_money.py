"""Money earning tests (stage clears, first clears, daily login) on a temp copy, in a temp data folder.
usage: python -I tests/test_money.py <account.json>
"""
import os, shutil, sys, tempfile
data = tempfile.mkdtemp()
os.environ['SNOWPEAK_DATA'] = data
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from snowpeak import config, daily, gamedata, rewards
from snowpeak.account import Account, Sync
from snowpeak.handlers import HANDLERS
assert os.path.abspath(daily.DATA) == os.path.abspath(data), 'daily.DATA not redirected'

tmp = os.path.join(data, 'acc.json'); shutil.copy(sys.argv[1], tmp)
acc = Account.load(tmp)
fails = 0
SESSION = {}   # one connection: a stage start and its settlement share the session

class Ctx:
    def __init__(self):
        self.account, self.session, self.sync, self.lineups, self.dirty, self.reply_api = acc, SESSION, Sync(), [], False, None

def call(name, args):
    c = Ctx(); return c, HANDLERS[name](c, args)

def check(cond, msg):
    global fails
    print(('PASS ' if cond else 'FAIL ') + msg); fails += 0 if cond else 1

money = lambda: acc.premium()
m0 = money()
g = daily.login_reward(acc, today='2026-10-14')
check(g == config.get('money_daily_login') and money() == m0 + g, f'daily login reward +{g}')
check(daily.login_reward(acc, today='2026-10-14') == 0, 'only once per day')
check(daily.login_reward(acc, today='2026-10-15') == g, 'again the next day')

acc.p['Vigor'] = 240
m1 = money()
c, r = call('Daily_EnterLevel', {'nLevelID': 295, 'nMultiple': 1, 'nTeamID': 1})
c, r = call('Chapter_DealLevelSettlement', {'sCmd': 'Daily_LevelSettlement', 'tbParam': {'nID': 295, 'nSeed': r['nSeed']}})
check(money() == m1 + config.get('money_per_clear') and [*rewards.MONEY_ITEM, config.get('money_per_clear'), 2] in r['tbParam'][0],
      f'daily clear pays {config.get("money_per_clear")} Premium and shows it in the awards (Premium icon item)')
check([*rewards.GOLD_ITEM, config.get('gold_per_clear'), 2] in r['tbParam'][0],
      f'daily clear also pays {config.get("gold_per_clear")} Gold (gacha tickets)')

lid = next(l['ID'] for l in gamedata.table('chapter/level') if acc.get_attr(22, l['ID']) == 0)
m2 = money()
c, r = call('Chapter_EnterLevel', {'nID': lid, 'nMultiple': 1, 'bFree': True})
c, r = call('Chapter_DealLevelSettlement', {'sCmd': 'Chapter_LevelSettlement', 'tbParam': {'nID': lid, 'nSeed': r['nSeed']}})
check(money() == m2 + config.get('money_first_clear') + config.get('money_per_clear'), 'first story clear pays first-clear bonus + per-clear Money')
m3 = money()
c, r = call('Chapter_EnterLevel', {'nID': lid, 'nMultiple': 1, 'bFree': True})
call('Chapter_DealLevelSettlement', {'sCmd': 'Chapter_LevelSettlement', 'tbParam': {'nID': lid, 'nSeed': r['nSeed']}})
check(money() == m3 + config.get('money_per_clear'), 'replay pays per-clear Money only')
from snowpeak import clock, items
acc.set_attr(26, 0, 0)
rewards.add_premium(Ctx(), 30)
p0, g0 = money(), acc.get_attr(1, 5)
c, r = call('IBLogic_BuyGoods', {'nGoodsId': 201, 'nIndex': 2, 'nCount': 1})
check(money() == p0 - 30 and acc.get_attr(26, 0) - clock.now() >= 29 * 86400, f'monthly card bought for 30 Premium is active ({r})')
check(acc.get_attr(1, 5) == g0 + 300, 'monthly card pays its 300 Gold at once')
check(rewards.monthcard_daily(Ctx())[0] == [4, 3, 2, 1, 90], 'monthly card daily reward: 90 Gold')
end0 = acc.get_attr(26, 0)
rewards.grant(Ctx(), (5, 11, 1, 4), 1)
it = acc.find_stack(5, 11, 1, 4)
api, res, _ = items.use_item(Ctx(), it['Id'], 1)
check(acc.get_attr(26, 0) == end0 + 30 * 86400, f'a monthly card box from the bag adds 30 days ({res})')
shutil.rmtree(data, ignore_errors=True)
print('FAILED' if fails else 'ALL PASSED', fails)
sys.exit(1 if fails else 0)
