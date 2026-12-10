"""Item use tests (stamina drinks) on a temporary copy of an account file.
usage: python -I tests/test_items.py <account.json>
"""
import os, shutil, sys, tempfile
os.environ['SNOWPEAK_DATA'] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from snowpeak import items, pb, rewards
from snowpeak.account import Account, Sync, unpack_gdpl
from snowpeak.handlers import HANDLERS

tmp = os.path.join(tempfile.mkdtemp(), 'acc.json')
shutil.copy(sys.argv[1], tmp)
acc = Account.load(tmp)
fails = 0

class Ctx:
    def __init__(self):
        self.account, self.session, self.sync, self.lineups, self.dirty, self.reply_api = acc, {}, Sync(), [], False, None

def check(cond, msg):
    global fails
    print(('PASS ' if cond else 'FAIL ') + msg); fails += 0 if cond else 1

def vigor_boxes():
    return [it for it in acc.p['Items'] if unpack_gdpl(it['Template'])[0] == 4
            and (rewards.others(unpack_gdpl(it['Template'])) or {}).get('LuaType') == 'vigor_box']

stack = next((it for it in vigor_boxes() if not it.get('Expiration') and it.get('Count', 0) >= 2), None)
check(stack is not None, 'the save has a stack of stamina drinks')
per = int(rewards.others(unpack_gdpl(stack['Template']))['Param1'])
c = Ctx(); v0 = rewards.vigor(c); n0 = stack['Count']
api, res, note = items.use_item(c, stack['Id'], 2)
check(api == 'Item_OpenBox' and res == {'tbAward': [[4, 2 * per]]}, f'reply {api} {res} ({note})')
check(rewards.vigor(c) == v0 + 2 * per and c.sync.core.get('2') == v0 + 2 * per, f'stamina {v0} -> {v0 + 2 * per}, synced')
check(stack['Count'] == n0 - 2 and c.sync.items[stack['Id']]['Count'] == n0 - 2, 'two drinks consumed, synced')
check(pb.decode(c.sync.encode(), pb.NTF_SYNC_PLAYER).get('Core'), 'sync encodes')

c = Ctx(); api, res, note = items.use_item(c, stack['Id'], 10 ** 6)
check(res == {'tbAward': []} and c.sync.empty(), 'using more than owned does nothing (but still replies)')
c = Ctx(); api, res, note = items.use_item(c, 999999999, 1)
check(res == {'tbAward': []}, 'unknown item still replies')

last = stack['Count']; c = Ctx(); items.use_item(c, stack['Id'], last)
check(acc.item(stack['Id']) is None and stack not in acc.p['Items'], 'an emptied stack is removed from the save')
check(c.sync.items[stack['Id']]['Count'] == 0, '... and synced with Count 0')

# expiring drinks: VigorBox_Use {tbList} (the stack above is used up, so a new drink of the same kind)
tpl = unpack_gdpl(stack['Template'])
acc.add_item(*tpl, count=1)
exp = vigor_boxes()[0]
c = Ctx(); v0 = rewards.vigor(c)
r = HANDLERS['VigorBox_Use'](c, {'tbList': [exp['Id']]})
per = int(rewards.others(unpack_gdpl(exp['Template']))['Param1'])
check(r == {'tbAward': [[4, per]]} and rewards.vigor(c) == v0 + per, f'VigorBox_Use {r}')

# stamina drinks from rewards go into the bag (UseMode 2), they are not drunk at once
c = Ctx(); v0 = rewards.vigor(c); before = sum(it.get('Count', 1) for it in vigor_boxes() if it['Template'] == stack['Template'])
rewards.grant(c, tpl, 3)
after = sum(it.get('Count', 1) for it in vigor_boxes() if it['Template'] == stack['Template'])
check(after == before + 3 and rewards.vigor(c) == v0, f'granted drinks kept: {before} -> {after}, stamina {v0} unchanged')

# Gold -> stamina / Silver (Cash_Exchange target 4 / 3): today's price row, counter in attribute 70
from snowpeak import clock, gacha, gamedata
c = Ctx(); gacha.exchange_refresh(c)
acc.set_attr(rewards.CURRENCY_GROUP, 5, 1000)
for k in (1, 2): acc.set_attr(70, k, 0)
rows = {int(r['Times']): r for r in gamedata.table('cash/vigor_exchange')}
v0 = rewards.vigor(c)
r1 = HANDLERS['Cash_Exchange'](c, {'nExhcangeCash': 2, 'nCost': 30, 'nExhcangTarget': 4})
r2 = HANDLERS['Cash_Exchange'](c, {'nExhcangeCash': 2, 'nCost': 40, 'nExhcangTarget': 4})
spent = int(rows[1]['Cost']) + int(rows[2]['Cost']); gained = int(rows[1]['Vigor']) + int(rows[2]['Vigor'])
check(r1 == {'nCashType': 4, 'nCount': int(rows[1]['Vigor'])} and r2 is not None, f'stamina bought twice: {r1} {r2}')
check(rewards.vigor(c) == v0 + gained and acc.get_attr(rewards.CURRENCY_GROUP, 5) == 1000 - spent, f'stamina +{gained}, Gold -{spent}')
check(acc.get_attr(70, 1) == 2 and c.sync.core.get('2') == v0 + gained, 'purchase counter 2, stamina synced')
s0 = acc.get_attr(rewards.CURRENCY_GROUP, 7); srow = next(r for r in gamedata.table('cash/silver_exchange') if int(r['Times']) == 1)
r = HANDLERS['Cash_Exchange'](c, {'nExhcangeCash': 2, 'nCost': 10, 'nExhcangTarget': 3})
check(acc.get_attr(rewards.CURRENCY_GROUP, 7) == s0 + int(srow['Silver']) and acc.get_attr(70, 2) == 1, f'Silver bought: {r}')
acc.set_attr(rewards.CURRENCY_GROUP, 5, 0)
r = HANDLERS['Cash_Exchange'](c, {'nExhcangeCash': 2, 'nCost': 50, 'nExhcangTarget': 4})
check(isinstance(r, dict) and r.get('sErr') and acc.get_attr(70, 1) == 2, 'no Gold: refused, counter unchanged')
acc.p['ExchangeDay'] = '2000-01-01'; c = Ctx(); gacha.exchange_refresh(c)
check(acc.get_attr(70, 1) == 0 and acc.get_attr(70, 2) == 0 and 'ExchangeDay' not in acc.wire_player(), 'new day: counters reset, day key stays server-side')
print('FAILED' if fails else 'ALL PASSED (items)', fails)
sys.exit(1 if fails else 0)
