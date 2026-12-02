"""Event 1 roguelike (dlcrogue.py) on a temporary copy of an account file: enter, formation, moves, a fight with its
settlement, a random event, a shop (buy, refresh, revive), page change, tasks and reset.
usage: python tests/test_dlcrogue.py <account.json>
"""
import json, os, shutil, sys, tempfile
os.environ['SNOWPEAK_DATA'] = tempfile.mkdtemp()
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from snowpeak import dlcrogue, gamedata, quests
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
def s(sid, default):
    return dlcrogue._sget(Ctx(), sid, default)

row = next(r for r in gamedata.table('dlc/dlc1/rogue/activities') if r['ID'] == 1)
dlcrogue.period = lambda: row
_, r = call('RogueLogic_EnterRogue')
call('RogueLogic_ResetRogue')
base, path, roles = s(dlcrogue.BASE, {}), s(dlcrogue.PATH, {}), s(dlcrogue.ROLE, {})
check(r == {} and base['nMapID'] == 10001 and base['nCurNode'] == 10001 and path['10001']['nState'] == 2, f'enter: fresh run on map 10001 ({base})')
check(dlcrogue.cash(Ctx()) == 200 and roles and all(v['nCurHP'] == 100 for v in roles.values()), f'enter: 200 feathers, {len(roles)} characters at full health')
_, d = call('RogueLogic_FetchDailyBuff')
check(len(d['tbDailyBuffRole']) == 3 and len(d['tbDailyBuff']) == 3, f'daily roles and buffs {d}')

card = dlcrogue._owned_cards(Ctx())[0]['Id']
call('RogueLogic_ChangeFormation', {'tbFormation': [[card, False], [0], [0]]})
check(s(dlcrogue.FORM, [])[0] == {'RoleID': card, 'nGot': 1}, 'formation saved')

_, m = call('RogueLogic_ClientMoveNext', {'nID': 10021})
check('sError' in m, 'cannot jump past the shop')
ap = s(dlcrogue.BASE, {})['nAvaActTimes']
_, m = call('RogueLogic_ClientMoveNext', {'nID': 10011})
base, goods = s(dlcrogue.BASE, {}), s(dlcrogue.GOODS, {})
check(m == {} and base['nCurNode'] == 10011 and base['nAvaActTimes'] == ap - 1 and goods.get('10011'), f'moved to the shop, 1 action point used, goods {goods.get("10011")}')
gid = goods['10011'][0]['nGoodsID']
before = dlcrogue.cash(Ctx())
_, b = call('RogueLogic_FinishNode', {'nID': 10011, 'nType': 3, 'nGoodsID': gid})
check(b == [] and dlcrogue.cash(Ctx()) < before and s(dlcrogue.GOODS, {})['10011'][0]['nBuyState'] == 1, f'bought goods {gid}')
_, b2 = call('RogueLogic_FinishNode', {'nID': 10011, 'nType': 3, 'nGoodsID': gid})
check('sError' in b2, 'cannot buy it twice')
_, rf = call('RogueLogic_RefreshShopGoods', {'nNodeID': 10011})
check(rf == {} and s(dlcrogue.BASE, {})['nRefreshTimes'] == 1, 'first refresh is free')
call('RogueLogic_FinishNode', {'nID': 10011, 'nType': 3})
check(s(dlcrogue.PATH, {})['10011']['nState'] == 2, 'left the shop')

call('RogueLogic_ClientMoveNext', {'nID': 10021})
_, e = call('RogueLogic_FinishNode', {'nID': 10021, 'nType': 1, 'nLevelID': 4394, 'nState': 1})
check(isinstance(e, list) and e[0].get('nSeed'), 'fight entered with a seed')
before = dlcrogue.cash(Ctx())
_, st = call('Chapter_DealLevelSettlement', {'sCmd': 'Rogue_LevelSettlement', 'tbParam': {'nID': 10021, 'nType': 1, 'nLevelID': 4394, 'nState': 2, 'tbKill': {'a': 3, 'b': 2}, 'tbHP': [40.5]}})
key = f'{card}_P'
check(st['tbParam'][0]['Awards'] and dlcrogue.cash(Ctx()) > before and s(dlcrogue.ROLE, {})[key]['nCurHP'] == 40.5, f'fight won: {st["tbParam"]}, health kept')
check(quests.get(acc, quests.G_QUEST, 8031)[0] == 5 and quests.get(acc, quests.G_QUEST, 8010)[0] == 1, 'tasks: kills and wins counted')

call('RogueLogic_ClientMoveNext', {'nID': 10031})
nb = len(s(dlcrogue.BUFF, []))
_, rr = call('RogueLogic_FinishNode', {'nID': 10031, 'nType': 2, 'nSelectIndex': 1})
check(rr == [] and len(s(dlcrogue.BUFF, [])) == nb + 1 and s(dlcrogue.PATH, {})['10031']['nSelectIndex'] == 1, 'random event: buff gained')

roles = s(dlcrogue.ROLE, {}); roles[key].update(nIsDead=1, nCurHP=0); dlcrogue._sset(Ctx(), dlcrogue.ROLE, roles)
dlcrogue.set_cash(Ctx(), 500)
call('RogueLogic_ClientMoveNext', {'nID': 10043}) if 10043 in (dlcrogue._node(10001, 10031).get('Next') or []) else None
cur = s(dlcrogue.BASE, {})['nCurNode']
_, rv = call('RogueLogic_ReviveRole', {'nID': cur, 'nType': 3, 'sRoleKey': key})
check(rv == {} and not s(dlcrogue.ROLE, {})[key]['nIsDead'] and dlcrogue.cash(Ctx()) == 460, 'revived for 40 feathers')

p = s(dlcrogue.PATH, {}); b = s(dlcrogue.BASE, {})
last = dlcrogue._node(10001, 10121) or {}
p[str(10121)] = {'nState': 2}; b['nCurNode'] = 10121; dlcrogue._sset(Ctx(), dlcrogue.PATH, p); dlcrogue._sset(Ctx(), dlcrogue.BASE, b)
nxt = next((n for n in last.get('Next') or [] if (dlcrogue._node(10001, n) or {}).get('Node') == 0), None)
_, pg = call('RogueLogic_FinishNode', {'nID': nxt, 'nType': 0})
check(nxt and pg == [] and s(dlcrogue.BASE, {})['nCurNode'] == nxt, f'page change to {nxt} without an action point')

for i in (8001,):
    quests._put(Ctx(), quests.G_QUEST, i, 4, False)
_, q = call('RogueLogic_QuickGetReward', {'tbIdList': [8001, 8002]})
check(len(q['tbAwards']) == 1 and quests.get(acc, quests.G_QUEST, 8001)[1], f'task reward claimed {q}')

call('RogueLogic_ResetRogue')
check(s(dlcrogue.BASE, {})['nCurNode'] == 10001 and dlcrogue.cash(Ctx()) == 200 and quests.get(acc, quests.G_QUEST, 8001) == (0, 0), 'reset: new run, tasks cleared')
call('RogueLogic_ShowOpenStory')
check(acc.get_str_attr(25, 9999).isdigit(), 'opening story time saved')
print('ALL PASS' if not fails else f'{fails} FAILED')
sys.exit(1 if fails else 0)
