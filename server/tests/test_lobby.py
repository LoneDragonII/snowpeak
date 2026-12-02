"""Lobby scene / interactive room tests on a temporary copy of an account file.
usage: python -I tests/test_lobby.py <account.json>
"""
import os, shutil, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from snowpeak import gamedata
from snowpeak.account import Account, Sync, unpack_gdpl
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

scenes = gamedata.table('main/scene_change')
owned = next(r for r in scenes if r.get('UnlockItem') and acc.find_stack(*r['UnlockItem'][:4]))
c, r = call('RandomShowGirl_SetMainBg', {'b3D': True, 'tbId': [owned['Id']]})
check(c.reply_api is False and acc.get_attr(139, 401) == owned['Id'], 'random interactive scene list saved, no reply')
c, r = call('ChangeMainScene', {'nId': owned['Id'], 'bClearRandom': True})
check(r == {} and acc.get_attr(132, 1) == owned['Id'], f'scene {owned["Id"]} (unlocked by {owned["UnlockItem"]}) saved')
check(acc.get_attr(139, 401) == 0 and c.sync.custom.get(str(139 << 16 | 401)) == 0, 'bClearRandom clears the random scene list (synced)')
locked = next((r for r in scenes if r.get('UnlockItem') and not acc.find_stack(*r['UnlockItem'][:4])), None)
if locked:
    c, r = call('ChangeMainScene', {'nId': locked['Id']})
    check(r.get('sErr') and acc.get_attr(132, 1) == owned['Id'], 'a scene whose outfit is not owned is refused')
c, r = call('ChangeMainScene', {'nId': 999999})
check(r.get('sErr'), 'unknown scene refused')

card = next(it for it in acc.p['Items'] if unpack_gdpl(it['Template'])[0] == 1)
skin = next(it for it in acc.p['Items'] if unpack_gdpl(it['Template'])[0] == 7)
c, r = call('EnterGirlRoom', {'nCardId': card['Id'], 'nSkinId': skin['Id']})
check(r == {'bOpen': True, 'nCardId': card['Id'], 'nSkinId': skin['Id']}, 'interactive room opens')
c, r = call('RecordConfession', {'nIdx': 5})
check(acc.get_attr(132, 15) == 1, 'confession recorded at attr 132/15')
c, r = call('GirlRoomLog', {'sLog': 'x'})
check(c.reply_api is False, 'room telemetry: no reply')
print('FAILED' if fails else 'ALL PASSED (lobby)', fails)
sys.exit(1 if fails else 0)
