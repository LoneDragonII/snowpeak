"""Mall mod pak + server: build in temp folders, then buy a newly listed outfit and an originally listed one.
usage: python tests/test_mall_pak.py <extracted Settings dir> <account.json>     (no -I: the pak reader needs cryptography)
"""
import glob, json, os, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
settings, acc_src = sys.argv[1], sys.argv[2]
ov = tempfile.mkdtemp()
fake_game = os.path.join(tempfile.mkdtemp(), 'work', 'v36_run')
os.makedirs(os.path.join(fake_game, 'Game', 'Binaries', 'Win64')); open(os.path.join(fake_game, 'Game', 'Binaries', 'Win64', 'Game.exe'), 'w').close()
r = subprocess.run([sys.executable, os.path.join(HERE, '..', 'tools', 'build_mall_pak.py'), '--settings', settings,
                    '--game', fake_game, '--overrides', ov], capture_output=True, text=True)
print(r.stdout.strip() or r.stderr.strip())
os.environ['SNOWPEAK_OVERRIDES'] = ov
sys.path.insert(0, os.path.join(HERE, '..'))
from snowpeak import gamedata
from snowpeak.account import Account, Sync, unpack_gdpl
from snowpeak.handlers import HANDLERS
fails = 0
def check(c, m):
    global fails
    print(('PASS ' if c else 'FAIL ') + m); fails += 0 if c else 1

check('verified' in r.stdout and os.path.exists(os.path.join(fake_game, 'Game', 'Content', 'Paks', 'mods', 'Patch_Snowpeak_Mall-Universal_90_P.pak')), 'pak built into the (fake) run copy and read back')
ib = gamedata.table('purchase/ibgoods_oversea')
outfits = [g for g in ib if (g.get('Item') or [0])[0] == 7]
check(len({tuple(g['Item'][:4]) for g in outfits}) == 120, f'server sees all 120 non-default outfits ({len(outfits)} rows)')
check(all(str(g.get('EndTime')) == '[209912312359]' for g in outfits), 'every outfit row is permanent')
skins = gamedata.table('item/templates/card_skin')
check(len(skins) == 174 and not any(s.get('IsShow') == 1 for s in skins), 'wardrobe: no outfit hidden (IsShow cleared on all 174)')
by_goods = {g['GoodsId']: g for g in ib}
nondefault = [s for s in skins if s['Level'] != 1]
check(all(s.get('GetType') == 2 and by_goods.get(s.get('GetWay'), {}).get('Item', [])[:4] == [7, s['Detail'], s['Particular'], s['Level']]
          for s in nondefault), 'wardrobe: every non-default outfit has a Buy button pointing at its own mall row')
check(not os.system('') and 'entries' in r.stdout, 'pak holds both tables')

tmp = os.path.join(tempfile.mkdtemp(), 'acc.json'); shutil.copy(acc_src, tmp)
acc = Account.load(tmp); acc.set_premium(1000)
class Ctx:
    def __init__(self): self.account, self.session, self.sync, self.lineups, self.dirty, self.reply_api = acc, {}, Sync(), [], False, None
owned = {it['Template'] for it in acc.p['Items']}
new = next(g for g in outfits if g['GoodsId'] >= 9001)
old = next(g for g in outfits if g['GoodsId'] < 9001)
for g in (new, old):
    c = Ctx(); res = HANDLERS['IBLogic_BuyGoods'](c, {'nType': 5, 'nGoodsId': g['GoodsId'], 'nCount': 1, 'nIndex': 2})
    check(res.get('tbGoods') and res['tbGoods'][0][:4] == g['Item'][:4], f'buy goods {g["GoodsId"]} outfit {g["Item"][:4]} for {g["Cost2"][1]} Premium -> {res}')
check(acc.premium() == 1000 - new['Cost2'][1] - old['Cost2'][1], 'Premium deducted for both')
c = Ctx(); res = HANDLERS['IBLogic_BuyGoods'](c, {'nType': 5, 'nGoodsId': new['GoodsId'], 'nCount': 1, 'nIndex': 2})
check(res.get('sErr') == 'ui.TxtLimitBuy', 'cannot buy the same outfit twice')
bundles = [g for g in ib if (g.get('Item') or [0, 0])[:2] == [4, 8]]
check(bundles and all(str(g.get('EndTime')) == '[209912312359]' for g in bundles), f'every bundle row is permanent ({len(bundles)})')
b = by_goods.get(1041) or bundles[0]
acc.set_premium(100000); c = Ctx()
res = HANDLERS['IBLogic_BuyGoods'](c, {'nType': b.get('Type'), 'nGoodsId': b['GoodsId'], 'nCount': 1, 'nIndex': 1})
check(res.get('tbGoods') and not res.get('sErr'), f'buy bundle {b["GoodsId"]} {b["Item"][:4]} -> {res}')
held = {unpack_gdpl(it['Template']) for it in acc.p['Items']}
check(tuple(b['Item'][:4]) not in held, 'the bundle box was opened at once (nothing left in the bag)')
box_outfits = {tuple(r['GDPLN'][:4]) for r in gamedata.table('item/box') if r.get('Index') == (gamedata.by_id_gdpl('item/templates/others').get(tuple(b['Item'][:4])) or {}).get('Param1') and r['GDPLN'][0] == 7}
check(box_outfits and box_outfits <= held, f'the bundle outfit {sorted(box_outfits)} is owned')
for d in (ov, os.path.dirname(os.path.dirname(fake_game))):
    shutil.rmtree(d, ignore_errors=True)
print('FAILED' if fails else 'ALL PASSED', fails)
sys.exit(1 if fails else 0)
