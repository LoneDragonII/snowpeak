"""Gacha tests on a temporary copy of an account file (needs the gacha pak overrides: tools/build_gacha_pak.py).
usage: python -I tests/test_gacha.py <account.json>
"""
import json, os, random, shutil, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from snowpeak import gacha, rewards
from snowpeak.account import Account, Sync, pack_gdpl, unpack_gdpl
from snowpeak.handlers import HANDLERS
tmp = os.path.join(tempfile.mkdtemp(), 'acc.json'); shutil.copy(sys.argv[1], tmp)
acc = Account.load(tmp)
fails = 0
def check(c, m):
    global fails
    print(('PASS ' if c else 'FAIL ') + m); fails += 0 if c else 1
class Ctx:
    def __init__(self): self.account, self.session, self.sync, self.lineups, self.dirty, self.reply_api = acc, {}, Sync(), [], False, None
def call(n, a):
    c = Ctx(); return c, HANDLERS[n](c, a)

pick = gacha.banner(1000)
check(pick and pick.get('Type') == 6 and len(pick.get('PickUp') or []) == 41, 'pick-up banner 1000 lists 41 characters')
chars = {tuple(p[1]) for p in pick['PickUp']}
check(all(gacha.banner(p[0]) for p in pick['PickUp']), 'every pick points at an existing sub-banner')
from snowpeak import gamedata
groups = sorted(gamedata.table('gacha/gacha_group'), key=lambda r: r['poolid'])
check(groups[0]['gachaid'] == 1000 and [r['poolid'] for r in groups] == list(range(1, len(groups) + 1)),
      'banner 1000 is the first echo screen tab; tab ids stay 1..n (the client walks them with ipairs)')

# rates: simulate the pick banner's family (SP: featured guaranteed by pull 100) with the official tables
b = gacha.banner(pick['PickUp'][0][0])
feat_g = next(tuple(e['GDPL']) for p in b['Pool'][1:] for e in gacha.pool(p))
rng = random.Random(7); st = {'item': 0, 'ten': 0, 'type': 1}
N = 200000; top = feat = 0; longest = gap = 0; ten_gap = longest_ten = 0
for _ in range(N):
    e, t = gacha.pull_once(b, st, rng)
    r = e['Rarity']; gap += 1; ten_gap += 1
    if r >= 4:
        longest_ten = max(longest_ten, ten_gap); ten_gap = 0
    if r == 6:
        top += 1; longest = max(longest, gap); gap = 0
        feat += tuple(e['GDPL']) == feat_g
rate = top / N * 100
check(1.0 <= rate <= 1.5, f'featured rate {rate:.2f}% (official consolidated 1.24%)')
check(longest <= 100, f'the featured character within 100 pulls, always (longest {longest})')
check(feat == top, 'every top-rarity pull is the featured character (no 50/50)')
check(longest_ten <= 10, f'a 4-star or better at least every 10 pulls (longest {longest_ten})')

# selection + a real 10-pull
target = next(p for p in pick['PickUp'] if tuple(p[1]) == (1, 8, 4, 1))   # character 8, 4th version
c, r = call('Gacha_PickUp', {'nId': 1000, 'nPickUp': 99999})
check(r.get('sErr'), 'a sub-banner not in the list is refused')
c, r = call('Gacha_PickUp', {'nId': 1000, 'nPickUp': target[0]})
check(r == {'nId': 1000, 'nPickUp': target[0]} and str(target[0]) in acc.get_str_attr(42, 1000), f'picked sub-banner {target[0]} saved')
sub = gacha.banner(target[0]); cost = sub['CastTen'][-1]
it = acc.find_stack(*cost[:4]); before = int(it['Count']) if it else 0
rewards.grant(Ctx(), cost[:4], 20)
c, r = call('Gacha_Launch', {'nId': 1000, 'bPickUp': True, 'nTime': 10})
check(len(r.get('tbAwards', [])) == 10 and len(r['tbTrigger']) == 10 and r['nId'] == 1000, f'10-pull: {r.get("tbAwards")}')
check(int(acc.find_stack(*cost[:4])['Count']) == before + 10, 'ten tickets used')
items = {it['Template'] for it in acc.p['Items']}
check(all(pack_gdpl(*g) in items or g[0] in (1,) for g in r['tbAwards']), 'every award is in the inventory')
check(acc.get_attr(5, 1) >= 10, 'total pull counter saved')

# new vs duplicate character
fresh = next(g for g in sorted(chars) if not gacha._owned_card(acc, g))
c = Ctx(); isnew = gacha.give_character(c, fresh)
card = gacha._owned_card(acc, fresh)
w = acc.item(int(card['Slots']['4'])); s = acc.item(int(card['Slots']['5']))
check(isnew and unpack_gdpl(w['Template'])[0] == 2 and unpack_gdpl(s['Template']) == (7, fresh[1], fresh[2], 1) and w['Flag'] & 1,
      f'new character {fresh}: default weapon + outfit equipped')
c = Ctx(); again = gacha.give_character(c, fresh)
check(not again and gacha._owned_card(acc, fresh) is card, 'duplicate: no second card (converted instead)')
for _ in range(100):                    # spend the rest of the tickets
    c, r = call('Gacha_Launch', {'nId': 1000, 'bPickUp': True, 'nTime': 10})
    if r.get('sErr'):
        break
check(r.get('sErr') == 'tip.gacha_lackmoney' and int(acc.find_stack(*cost[:4])['Count']) < 10, 'not enough tickets: refused')

# unlocking: at login, and after the featured character drops
c, r = call('Gacha_PickUp', {'nId': 1000, 'nPickUp': target[0]})
check(1000 in gacha.on_login(acc) and '"' not in acc.get_str_attr(42, 1000) and gacha._str_state(Ctx(), 1000)[2] == 0,
      'login unlocks the pick-up choice')
c, r = call('Gacha_PickUp', {'nId': 1000, 'nPickUp': target[0]})
base = gacha._base_sid(sub); acc.set_attr(5, base + 1, 99)          # next pull hits the guarantee
rewards.grant(Ctx(), sub['CastOne'][-1][:4], 1)
c, r = call('Gacha_Launch', {'nId': 1000, 'bPickUp': True, 'nTime': 1})
check(r['tbAwards'] == [[1, 8, 4, 1]] and gacha._str_state(Ctx(), 1000)[2] == 0, f'guaranteed featured {r["tbAwards"]}, then unlocked')

# weapon banner
wpick = gacha.banner(1100)
check(wpick and wpick['Type'] == 6 and len(wpick['PickUp']) >= 20 and all(p[1][0] == 2 for p in wpick['PickUp']),
      f'weapon pick-up banner 1100 lists {len(wpick["PickUp"])} signature weapons')
groups = sorted(gamedata.table('gacha/gacha_group'), key=lambda r: r['poolid'])
check([g['gachaid'] for g in groups[:2]] == [1000, 1100] and groups[0]['poolname'] == groups[1]['poolname'],
      'character and weapon banners share the first echo screen tab')
wp = wpick['PickUp'][0]
c, r = call('Gacha_PickUp', {'nId': 1100, 'nPickUp': wp[0]})
wsub = gacha.banner(wp[0]); rewards.grant(Ctx(), wsub['CastTen'][-1][:4], 10)
c, r = call('Gacha_Launch', {'nId': 1100, 'bPickUp': True, 'nTime': 10})
check(len(r.get('tbAwards', [])) == 10, f'weapon 10-pull: {r.get("tbAwards")}')
wb = gacha.banner(wp[0]); rng = random.Random(3); st = {'item': 0, 'ten': 0, 'type': 1}; gap = longest = 0
for _ in range(50000):
    e, _t = gacha.pull_once(wb, st, rng); gap += 1
    if e['Rarity'] == 6:
        longest = max(longest, gap); gap = 0
check(longest <= 80, f'featured weapon within 80 pulls, always (longest {longest})')

# standard banner: chosen rate-up (Gacha_UpSelect), half the top pulls and always after a miss
sb = gacha.banner(1); sel = gacha.selectable(sb)
c, r = call('Gacha_UpSelect', {'nId': 1, 'gdpl': [1, 99, 9, 9]})
check(r.get('sErr'), 'a rate-up that is not on the list is refused')
c, r = call('Gacha_UpSelect', {'nId': 1, 'gdpl': sel[0]})
check(r == {'nId': 1} and json.loads(acc.get_str_attr(42, 1))[0] == sel[0], f'rate-up {sel[0]} chosen on the standard banner')
rewards.grant(Ctx(), sb['CastTen'][0][:4], 3000)
tops = hits = misses_in_a_row = worst = 0
for _ in range(300):
    c, r = call('Gacha_Launch', {'nId': 1, 'nTime': 10})
    for g in r.get('tbAwards', []):
        e = next((x for x in gacha.pool('pool01') if list(x['GDPL'][:4]) == g), None)
        if e and e['Rarity'] == 5:
            tops += 1; hits += g == sel[0]
            misses_in_a_row = 0 if g == sel[0] else misses_in_a_row + 1; worst = max(worst, misses_in_a_row)
check(tops > 20 and worst <= 1 and 0.5 <= hits / tops <= 0.85, f'chosen rate-up: {hits} of {tops} top pulls, never two misses in a row')

# exchanges: Premium -> Gold -> tickets
acc.set_premium(500); dc = acc.get_attr(1, 5)
c, r = call('Cash_Exchange', {'nExhcangeCash': 1, 'nCost': 320, 'nExhcangTarget': 2})
check(acc.premium() == 180 and acc.get_attr(1, 5) == dc + 320, 'Premium -> Gold 1:1')
t0 = int((acc.find_stack(5, 21, 1, 5) or {'Count': 0})['Count'])
c, r = call('Item_Exchange', {'tbGDPLN': [5, 21, 1, 5, 2]})
check(int(acc.find_stack(5, 21, 1, 5)['Count']) == t0 + 2 and acc.get_attr(1, 5) == dc, 'two tickets for 320 Gold')
from snowpeak import gacha as G
recs = [json.loads(x) for x in G.records(acc, 'GACHA_1000')]
check(len(recs) >= 11 and all(set(x) == {'nTime', 'nId', 'nOrder', 'tbGDPL'} and x['nId'] == 1000 for x in recs), f'pull history kept for banner 1000 ({len(recs)} entries)')
try:
    acc.encode_login(); acc.encode_reconnect(); ok = True
except Exception as e:
    ok = repr(e)
check(ok is True, f'login and reconnect still encode with a pull history in the save ({ok})')
print('FAILED' if fails else 'ALL PASSED (gacha)', fails)
sys.exit(1 if fails else 0)
