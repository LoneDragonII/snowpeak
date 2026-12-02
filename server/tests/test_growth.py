import json, os, shutil, sys, tempfile
os.environ['SNOWPEAK_DATA'] = tempfile.mkdtemp()
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from snowpeak import gamedata, itemops, items, growth, growth_support, growth_weapon, rewards
from snowpeak.account import Account, Sync
from snowpeak.handlers import HANDLERS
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
G = lambda x: growth.gdpl(x if isinstance(x, dict) else {'Template': x})
card = next(i for i in acc.p['Items'] if G(i['Template'])[0] == 1 and 10 < int(i['Enhance'].get('Level') or 0) < 60)
lv0, ex0 = card['Enhance']['Level'], card['Enhance'].get('Exp', 0)
acc.p['Level'] = 80
rewards.grant(Ctx(), (5, 1, 1, 4), 50)
mat = acc.find_stack(5, 1, 1, 4)
acc.set_attr(1, 7, 10 ** 8)
_, r = call('GirlCard_UpdateLevel', {'Id': card['Id'], 'tbMaterials': [{'Id': mat['Id'], 'Num': 5}]})
check(r is None and card['Enhance']['Level'] > lv0 and acc.get_attr(1, 7) < 10 ** 8, f'card level {lv0} -> {card["Enhance"]["Level"]} with exp items and silver')
_, bad = call('GirlCard_UpdateLevel', {'Id': card['Id'], 'tbMaterials': [{'Id': mat['Id'], 'Num': 10 ** 6}]})
check(bad and bad.get('sErr'), 'card level refused without enough items')
row = growth.template('item/templates/card', G(card))
steps = growth.break_list(row['BreakMatID'])
b0 = card['Enhance'].get('Break', 0)
if b0 < len(steps):
    for m in steps[b0]: rewards.grant(Ctx(), m[:4], m[4])
    _, rb = call('GirlCard_UpByBreak', {'pId': card['Id'], 'nBreakLv': b0 + 1, 'tbMaterials': steps[b0]})
    check(rb == {} and card['Enhance']['Break'] == b0 + 1, f'card break {b0} -> {b0 + 1} with its table materials')
    _, rb2 = call('GirlCard_UpByBreak', {'pId': card['Id'], 'nBreakLv': b0 + 5})
    check(rb2.get('sErr'), 'card break refused for a wrong step')
fresh = next(i for i in acc.p['Items'] if G(i['Template'])[0] == 1)
fresh['Enhance']['Spines'] = []; fresh['Enhance']['Level'] = 80
cost, _, _ = growth._spine_cost(fresh, 1)
for m in cost: rewards.grant(Ctx(), m[:4], m[4] * 3)
c, r1 = call('GirlSpine_ChildUnLock', {'pId': fresh['Id'], 'tbInfo': {'Indx': 1, 'InSubIdx': 1}})
_, r2 = call('GirlSpine_ChildUnLock', {'pId': fresh['Id'], 'tbInfo': {'Indx': 1, 'InSubIdx': 1}})
check(r1.get('tb', {}).get('SubIdx') == 1 and fresh['Enhance']['Spines'][0] & 1 and r2.get('sErr'), 'nerve node 1-1 unlocked once')
data = growth.spine_data(Ctx(), G(fresh)[1])
check(data[str(G(fresh)[2])]['ns'] == 1, 'nerve stage recorded in the character string attribute')
_, rs = call('GirlSpine_ChildNodeReset', {'pId': fresh['Id']})
data = growth.spine_data(Ctx(), G(fresh)[1])
check(fresh['Enhance']['Spines'][0] == 0 and rs['tbItem'] and sum(data[str(G(fresh)[2])]['tbn']) > 0, 'nerve reset refunds into the character stash')
fresh['Enhance']['Spines'] = []
for m in cost: rewards.grant(Ctx(), m[:4], m[4] * 3)
_, r3 = call('GirlSpine_ChildUnLock', {'pId': fresh['Id'], 'tbInfo': {'Indx': 1, 'InSubIdx': 1}})
check(not r3.get('sErr'), 'nerve node bought again using the stash first')
call('GirlCard_SetRoleLikeFlag', {'nCardID': fresh['Id'], 'nFlag': 1}); call('GirlCard_SetRoleLeave', {'tbID': [fresh['Id']], 'nValue': 1})
check(fresh['Flag'] & 64 and fresh['Flag'] & 8, 'favourite and leave-after-ultimate flags')
fresh['Enhance']['ProLevel'] = 0; fresh['Enhance']['Level'] = 80; fresh['Enhance']['Break'] = 30
_, p1 = call('GirlCard_ProLevelPromote', {'nID': fresh['Id']})
_, pa = call('GirlCard_ReceiveProLevelAward', {'nID': fresh['Id']}); _, pb = call('GirlCard_ReceiveProLevelAward', {'nID': fresh['Id']})
check(fresh['Enhance']['ProLevel'] == 1 and pa['tbAward'] and not pb['tbAward'], 'pro level 1 and its reward once')
unowned = next(r for r in gamedata.table('item/templates/card') if r.get('Pieces') and not any(G(i['Template']) == (r['Genre'], r['Detail'], r['Particular'], r['Level']) for i in acc.p['Items']))
for m in unowned['Pieces']: rewards.grant(Ctx(), m[:4], m[4])
call('GirlCard_UnLockCharacter', {'g': unowned['Genre'], 'd': unowned['Detail'], 'p': unowned['Particular'], 'l': unowned['Level']})
check(any(G(i['Template']) == (unowned['Genre'], unowned['Detail'], unowned['Particular'], unowned['Level']) for i in acc.p['Items']), 'character unlocked from her fragments')
GW = growth_weapon
w = next(i for i in acc.p['Items'] if G(i)[0] == 2 and G(i)[2] != 255 and int(i['Enhance'].get('Level') or 1) < 20)
w['Enhance']['Break'] = 0; w['Enhance']['Level'] = 1; w['Enhance']['Exp'] = 0
food = acc.add_item(2, 1, 255, 1, count=1, enhance={'Level': 1})
rewards.grant(Ctx(), (5, 2, 1, 4), 200)
exp_item = acc.find_stack(5, 2, 1, 4)
from snowpeak import quests
quests.resets(Ctx())
wq = [(g, i) for g, i, r, _ in quests.active() if r.get('Type') == GW.T_WEAPON_UPGRADE and not quests.get(acc, g, i)[1]]
wq_before = {k: quests.get(acc, *k)[0] for k in wq}
_, u = call('Weapon_Upgrade', {'Id': w['Id'], 'tbMat': [[exp_item['Id'], 50], [food['Id'], 1]]})
check(all(quests.get(acc, *k)[0] == wq_before[k] + 1 for k in wq), f'weapon upgrade counts "upgrade any weapon" missions {wq}')
cap = GW.level_cap(w)
check(not u.get('sErr') and w['Enhance']['Level'] == cap and u['bMaxUnLock'] and acc.item(food['Id']) is None, f'weapon levelled to its break cap {cap}, fodder weapon used up')
row = GW._row(w)
for m in GW._break_mats(row, 1): rewards.grant(Ctx(), m[:4], m[4])
c, b = call('Weapon_Break', {'Id': w['Id']})
check(b is None and w['Enhance']['Break'] == 1 and GW.level_cap(w) > cap, f'weapon break 1, cap now {GW.level_cap(w)}')
twin = acc.add_item(*G(w), count=1, enhance={'Level': 1})
_, ev = call('Weapon_Evolution', {'Id': w['Id'], 'nItemId': twin['Id']})
check(ev is None and w['Enhance'].get('Evolue') == 1 and acc.item(twin['Id']) is None, 'weapon evolution with a duplicate')
part = next(i for i in acc.p['Items'] if G(i)[0] == 6)
call('Weapon_ReplacePart', {'Id': w['Id'], 'Type': 3, 'PartId': part['Id']})
check(acc.slot(w, 3) == part['Id'] and part['Flag'] & 1, 'weapon part fitted')
call('Weapon_ShowDefaultPart', {'Id': w['Id'], 'nFlag': 1}); call('Weapon_SetAssignShowDefaultPart', {'Id': w['Id'], 'nType': 3, 'nFlag': 1})
check(w['Flag'] & 16 and w['Enhance']['Affixs'][1] >> 3 & 1, 'weapon default-part display settings')

sup = next(i for i in acc.p['Items'] if G(i)[0] == 3 and not int(i.get('Flag') or 0) & 1)
hero = next(i for i in acc.p['Items'] if G(i)[0] == 1)
kind = G(sup)[1]
c, e = call('SupporterCard_Equip', {'EqId': hero['Id'], 'beEqId': sup['Id'], 'EqSlot': kind, 'Model': 1})
check(c.reply_api == 'Logistics_Equip' and acc.slot(hero, growth_support.team_slot(hero, kind, acc)) == sup['Id'] and sup['Flag'] & 1, f'logistics {sup["Id"]} equipped in slot {kind}')
other = next(i for i in acc.p['Items'] if G(i)[0] == 1 and i is not hero)
c, e2 = call('SupporterCard_Equip', {'EqId': other['Id'], 'beEqId': sup['Id'], 'EqSlot': kind, 'Model': 1})
check(c.reply_api == 'Logistics_Confirm', 'moving logistics from another character asks first')
c, e3 = call('SupporterCard_Equip', {'EqId': other['Id'], 'beEqId': sup['Id'], 'EqSlot': kind, 'Model': 1, 'bForce': True})
check(acc.slot(hero, kind) != sup['Id'] and acc.slot(other, growth_support.team_slot(other, kind, acc)) == sup['Id'], 'forced move takes it off the first character')
lv0 = sup['Enhance'].get('Level', 1)
rewards.grant(Ctx(), (5, 3, 1, 4), 20)
m = acc.find_stack(5, 3, 1, 4)
c, up = call('SupporterCard_Upgrade', {'Id': sup['Id'], 'tbMaterials': [{'Id': m['Id'], 'Num': 5}]})
check(c.reply_api == 'Logistics_Upgrade' and sup['Enhance']['Level'] > lv0, f'logistics level {lv0} -> {sup["Enhance"]["Level"]}')

boxes = {}
for r in gamedata.table('item/templates/others'):
    if r.get('LuaType') == 'itembox' and r.get('Param1'):
        kinds = {b.get('ObtainType') for b in gamedata.table('item/box') if b.get('Index') == r['Param1']}
        for k in kinds: boxes.setdefault(k, (r['Genre'], r['Detail'], r['Particular'], r['Level']))
for kind in ('Fix', 'Random'):
    g = boxes[kind]; rewards.grant(Ctx(), g, 2); bx = acc.find_stack(*g)
    api, res, log = items.use_item(Ctx(), bx['Id'], 2)
    check(res['tbAward'] and (acc.item(bx['Id']) is None or acc.item(bx['Id'])['Count'] < 2), f'{kind} box {g} opened x2: {res["tbAward"][:3]}')
g = boxes['Select']; rewards.grant(Ctx(), g, 1); bx = acc.find_stack(*g)
o = rewards.others(g)
choice = next(b for b in gamedata.table('item/box') if b.get('Index') == o['Param1'] and b['ObtainType'] == 'Select')
_, rs = call('Item_OpenBox', {'Id': bx['Id'], 'Count': 1, 'tbSelect': [{'nGroup': choice.get('Group'), 'tbGDPLN': choice['GDPLN']}]})
check(rs['tbAward'] and rs['tbAward'][0][:4] == choice['GDPLN'][:4], f'select box gives the chosen {choice["GDPLN"]}')

junk = acc.add_item(2, 1, 1, 1, count=1, enhance={'Level': 10, 'Exp': 50})
s0 = acc.get_attr(1, 7)
_, rc = call('Item_Recycle', {'tbItems': [junk['Id']]})
check(acc.item(junk['Id']) is None and len(rc['tbAward']) >= 2, f'weapon recycled for its reward and exp items: {rc["tbAward"]}')
call('Item_SetLock', {'ItemId': hero['Id'], 'Lock': True})
check(hero['Flag'] & 2, 'item locked')
skin = acc.item(acc.slot(hero, 5)) or next(i for i in acc.p['Items'] if G(i)[0] == 7)
_, st = call('GirlSkin_ChangeSkinType', {'nSkinId': skin['Id'], 'nType': 1})
check(st['nType'] == 1 and acc.slot(skin, 11) == 1, 'outfit form switched')
other_skin = next(i for i in acc.p['Items'] if G(i)[0] == 7 and i is not skin)
before = acc.slot(hero, 5)
call('GirlSkin_RandomChange', {'tbCardId': [hero['Id']], 'tbId': [other_skin['Id']]})
mid = acc.slot(hero, 5)
call('GirlSkin_ResetRandomChange', {})
check(mid == other_skin['Id'] and acc.slot(hero, 5) == before, 'random outfit worn, then the real one back')

from snowpeak import growth_support as GS
sup = next(i for i in acc.p['Items'] if (i['Template'] & 0xffff) == 3 and len(GS._row(i).get('AffixPool') or []) >= 3)
row = GS._row(sup)
if row.get('AffixCost'):
    acc.add_item(*row['AffixCost'][:4], count=50)
_, ra = call('SupporterCard_ResetAffix', {'Id': sup['Id']})
af = list(sup['Enhance']['Affixs'])
check(ra == {'Id': sup['Id']} and len(af) >= 8 and af[6] and af[7], f'logistics: third affix rerolled, new one waiting {af[6:8]}')
call('SupporterCard_SelectAffix', {'Id': sup['Id'], 'SelectNew': True})
check(sup['Enhance']['Affixs'][4:6] == af[6:8] and len(sup['Enhance']['Affixs']) <= 6, 'logistics: new affix kept')

card_row = next(r for r in gamedata.table('item/templates/card') if r.get('Pieces') and r.get('Color') == 5)
pc = card_row['Pieces'][0][:4]
acc.add_item(*pc, count=3)
before = growth.count_of(Ctx(), [5, 19, 1, 2])
call('ShopLogic_ConvertGirlPieces', [{'sGirlGDPL': '1-1-1-1', 'sPieceGDPLN': '-'.join(map(str, pc + [2]))}])
check(growth.count_of(Ctx(), pc) == 1 and growth.count_of(Ctx(), [5, 19, 1, 2]) == before + 20, 'spare character pieces converted (2 pieces -> 20)')
tb = acc.add_item(4, 6, 1, 1, count=2)
s7 = acc.get_attr(1, 15)
call('TokenBox_Use', {'tbList': [tb['Id'], tb['Id']]})
check(acc.get_attr(1, 15) == s7 + 6 and not acc.item(tb['Id']), 'token boxes opened into currency 7')

acc.add_item(5, 5, 1, 2, count=9)
a1, a3 = growth.count_of(Ctx(), [5, 5, 1, 1]), growth.count_of(Ctx(), [5, 5, 1, 3])
_, sy = call('ItemConsole_Synthesis', {'gdpl': [5, 5, 1, 3], 'nNum': 2})
_, de = call('ItemConsole_Decomposition', {'gdpl': [5, 5, 1, 2], 'nNum': 1})
check(sy['award'] == [[5, 5, 1, 3, 2]] and growth.count_of(Ctx(), [5, 5, 1, 3]) == a3 + 2 and de['award'] == [[5, 5, 1, 1, 2]] and growth.count_of(Ctx(), [5, 5, 1, 1]) == a1 + 2, 'item console: 6 -> 2 synthesized, 1 -> 2 broken down')

vb = acc.add_item(4, 2, 1, 6, count=3)
c3 = acc.get_attr(1, 7)
_, ex = call('Item_Expiration', {'tbItems': [[vb['Id'], 3]]})
check(not acc.item(vb['Id']) and ex == [[3, 300]] and acc.get_attr(1, 7) == c3 + 300, f'expired stamina drinks removed for 300 silver ({ex})')

# logistics: first two affixes (initial affix reroll, choice, directed reroll, directed-reroll item)
from snowpeak import growth_support as GS
isup = next(x for x in acc.p['Items'] if growth.gdpl(x)[0] == 3 and GS._row(x).get('InitialAffixCost') and not x.get('Expiration'))
irow = GS._row(isup)
for cst in irow['InitialAffixCost'] + [irow['FixedAffixCost']]:
    rewards.grant(Ctx(), cst[:4], cst[4] * 20)
acc.set_slot(isup, 1, 0); acc.set_attr(150, 1, 0)
first = list(growth.enh(isup).get('Affixs') or [])[:4]
_, r1 = call('SupporterCard_ResetInitialAffix', {'Id': isup['Id'], 'Index': 2})
pend = list(growth.enh(isup)['Affixs'][8:10])
_, r2 = call('SupporterCard_ResetInitialAffix', {'Id': isup['Id'], 'Index': 1})
check(r1 == {'Id': isup['Id']} and pend[0] and acc.slot(isup, 1) == 2 and r2 == '"error.BadParam"',
      f'initial affix 2 rerolled ({first} -> pending {pend}); the other one is locked out')
call('SupporterCard_SelectInitialAffix', {'Id': isup['Id'], 'Index': 2, 'SelectNew': True})
check(growth.enh(isup)['Affixs'][2:4] == pend and len(growth.enh(isup)['Affixs']) <= 8, 'the new affix taken')
for _ in range(12):
    call('SupporterCard_ResetInitialAffix', {'Id': isup['Id'], 'Index': 2})
    call('SupporterCard_SelectInitialAffix', {'Id': isup['Id'], 'Index': 2, 'SelectNew': False})
_, rf = call('SupporterCard_ReceiveFixedItem', {})
check(rf.get('tbRewards') and acc.get_attr(150, 1) == 1, f'12 rerolls give the directed-reroll item ({rf})')

print('ALL PASS' if not fails else f'{fails} FAILED'); sys.exit(1 if fails else 0)
