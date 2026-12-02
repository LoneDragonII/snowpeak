"""Regression tests for equipment/lineup handlers, on a temporary copy of an account file.
Covers the two bugs from the 2026-10-13 offline test:
  1. swapping back to the original weapon did nothing (old weapon kept FLAG_USE, client thought it was equipped)
  2. editing a team hung on "saving" (reply was sent as "Lineup_Update"; the client only listens for "UpdateLineup")
usage: python -I tests/test_equipment.py <account.json>
"""
import os, shutil, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from snowpeak.account import Account, Sync
from snowpeak.handlers import HANDLERS, SLOT_WEAPON, SLOT_SKIN, FLAG_USE

tmp = os.path.join(tempfile.mkdtemp(), 'acc.json')
shutil.copy(sys.argv[1], tmp)
acc = Account.load(tmp)
fails = 0

class Ctx:
    def __init__(self):
        self.account, self.session, self.sync, self.lineups, self.dirty, self.reply_api = acc, {}, Sync(), [], False, None

def call(name, args):
    c = Ctx(); r = HANDLERS[name](c, args); return c, r

def check(cond, msg):
    global fails
    print(('PASS ' if cond else 'FAIL ') + msg)
    fails += 0 if cond else 1

def is_card(it): return (it['Template'] & 0xffff) == 1
def is_weapon(it): return (it['Template'] & 0xffff) == 2
def wtype(it): return (it['Template'] >> 16) & 0xffff   # weapon Detail = weapon class

print('flags repaired on load:', acc.repaired)
card = next(c for c in acc.p['Items'] if is_card(c) and acc.slot(c, SLOT_WEAPON))
orig = acc.item(acc.slot(card, SLOT_WEAPON))
held = {acc.slot(c, SLOT_WEAPON) for c in acc.p['Items'] if is_card(c)}
free = next(w for w in acc.p['Items'] if is_weapon(w) and w['Id'] not in held and wtype(w) == wtype(orig))
check(orig['Flag'] & FLAG_USE, 'equipped weapon has FLAG_USE after load')

c, _ = call('Weapon_Replace', {'CardId': card['Id'], 'Id': free['Id']})
check(acc.slot(card, SLOT_WEAPON) == free['Id'], 'replace equips the new weapon')
check(free['Flag'] & FLAG_USE and not orig['Flag'] & FLAG_USE, 'replace moves FLAG_USE from old to new weapon')
check(orig['Id'] in c.sync.items and free['Id'] in c.sync.items and card['Id'] in c.sync.items, 'replace syncs card + both weapons')

c, _ = call('Weapon_Replace', {'CardId': card['Id'], 'Id': orig['Id']})
check(acc.slot(card, SLOT_WEAPON) == orig['Id'] and orig['Flag'] & FLAG_USE and not free['Flag'] & FLAG_USE,
      'swapping back to the original weapon works (bug 1)')

other = next(c for c in acc.p['Items'] if is_card(c) and c is not card and acc.slot(c, SLOT_WEAPON))
wo = acc.slot(other, SLOT_WEAPON)
call('Weapon_Exchange', {'CardIdA': card['Id'], 'CardIdB': other['Id']})
check(acc.slot(card, SLOT_WEAPON) == wo and acc.slot(other, SLOT_WEAPON) == orig['Id'], 'exchange swaps weapons between two cards')
call('Weapon_Exchange', {'CardIdA': card['Id'], 'CardIdB': other['Id']})

skins = [s for s in acc.p['Items'] if (s['Template'] & 0xffff) == 7 and ((s['Template'] >> 16) & 0xffff) == ((card['Template'] >> 16) & 0xffff)]
if len(skins) >= 2:
    cur = acc.slot(card, SLOT_SKIN); new = next(s for s in skins if s['Id'] != cur)
    call('GirlSkin_Change', {'CardId': card['Id'], 'Id': new['Id']})
    check(acc.slot(card, SLOT_SKIN) == new['Id'] and new['Flag'] & FLAG_USE, 'outfit change equips and flags the new outfit')

lu = acc.p['Solutions'][0]
c, r = call('Lineup_Update', {'index': lu['Index'], 'name': '', 'member1': lu.get('Member1', 0),
                              'member2': lu.get('Member3', 0), 'member3': lu.get('Member2', 0)})
check(c.reply_api == 'UpdateLineup' and r == {} and c.lineups and c.dirty, 'Lineup_Update replies as UpdateLineup (bug 2)')
c, r = call('Lineups_Update', [{'index': lu['Index'], 'member1': lu.get('Member1', 0)}])
check(c.reply_api == 'UpdateLineup', 'Lineups_Update replies as UpdateLineup')

print('FAILED' if fails else 'ALL PASSED', fails)
sys.exit(1 if fails else 0)
