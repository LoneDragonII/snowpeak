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
print('FAILED' if fails else 'ALL PASSED (items)', fails)
sys.exit(1 if fails else 0)
