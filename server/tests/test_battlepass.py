"""Battle pass tests: the chosen event's season (event pak built into a temporary "work" folder), on a temporary copy
of an account file, in a temp data folder.
usage: python -I tests/test_battlepass.py <account.json>
"""
import json, os, shutil, subprocess, sys, tempfile
os.environ['SNOWPEAK_DATA'] = tempfile.mkdtemp()
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
sys.path.insert(0, os.path.join(HERE, '..'))
from snowpeak import battlepass, clock, events, gamedata
from snowpeak.account import Account, Sync
from snowpeak.handlers import HANDLERS
tmp = os.path.join(tempfile.mkdtemp(), 'acc.json'); shutil.copy(sys.argv[1], tmp)
acc = Account.load(tmp)
fails = 0
def check(c, m):
    global fails
    print(('PASS ' if c else 'FAIL ') + m); fails += 0 if c else 1
class Ctx:
    def __init__(self): self.account, self.session, self.sync, self.lineups, self.dirty, self.reply_api = acc, {}, Sync(), [], False, None
def call(api, a=None):
    c = Ctx(); return c, HANDLERS[api](c, a)

work = os.path.join(tempfile.mkdtemp(), 'work', 'game')
os.makedirs(os.path.join(work, 'Game', 'Content', 'Paks', 'mods'))
events.select(33)
r = subprocess.run([sys.executable, os.path.join(HERE, '..', 'tools', 'build_event_pak.py'),
                    '--settings', os.path.join(ROOT, 'research', 'gamedata', 'v36', 'Game', 'Content', 'Settings'), '--game', work],
                   capture_output=True, text=True, env=dict(os.environ, SNOWPEAK_KEYS=os.path.join(ROOT, 'research', 'gamedata')))
check(r.returncode == 0, 'event pak for event 33 built ' + (r.stderr[-200:] if r.returncode else ''))
for f in (gamedata.table, gamedata.by_id, gamedata.by_id_gdpl):
    f.cache_clear()
events.on_login(acc, log=lambda *a: None)

row = battlepass.season()
check(row and row['ID'] == 21, f'event 33 (Nov-Dec 2025) opens its own season: {row and row["ID"]}')
c, res = call('BattlePassLogic_ClientRefresh')
check(acc.get_attr(25, 1) == 21 and acc.get_attr(25, 2) == 2 and acc.get_attr(25, 3) == 0,
      'refresh: account moved to season 21, premium track unlocked, fresh exp')
c, res = call('BattlePassLogic_FirstOpen')
check(acc.get_attr(25, 11) == 1, 'first open recorded')

battlepass.add_exp(Ctx(), 5500)                         # level 5
c, res = call('BattlePassLogic_GetPassAward')
lv = battlepass.levels(21)
n = lambda aw: 0 if not aw else (1 if not isinstance(aw[0], list) else len(aw))
want = sum(n(lv[l].get('NormalAward')) + n(lv[l].get('AdvanceAward')) for l in range(1, 6))
check(len(res['tbAwards']) == want and acc.get_attr(25, 100) == 5 and acc.get_attr(25, 200) == 5,
      f'levels 1-5 claimed on both tracks ({len(res["tbAwards"])} rewards)')
c, res = call('BattlePassLogic_GetPassAward')
check(res['tbAwards'] == [], 'nothing twice')

dc = acc.get_attr(1, 5); acc.set_attr(1, 5, 1000)
c, res = call('BattlePassLogic_BuyLevel', {'nLevel': 2})
check(res == {} and acc.get_attr(1, 5) == 1000 - 2 * 200 and battlepass.level(Ctx(), row) == 7, 'bought 2 levels for 400 Gold')
acc.set_attr(1, 5, 10)
c, res = call('BattlePassLogic_BuyLevel', {'nLevel': 1})
check(res.get('sErr'), 'not enough Gold: refused')

from snowpeak import quests
mid = next(int(i) for k in ('Daily', 'Weekly', 'Normal') for i in (row.get(k) or []) if int(i) in quests._quest())
qr = quests._quest()[mid]
quests.resets(Ctx()); quests._put(Ctx(), quests.G_QUEST, mid, int(qr.get('CheckValue') or 1), False)
c, res = call('BattlePassLogic_QuickGetReward', {'tbIdList': [[1, mid]]})
check(res['tbAwards'] and quests.get(acc, quests.G_QUEST, mid)[1], f'quick claim with [type, id] pairs: mission {mid} claimed')

# exp from a story stage clear
from snowpeak import handlers
lid = next(iter(gamedata.by_id('chapter/level')))
before = acc.get_attr(25, 3)
handlers.chapter_settle(Ctx(), {'nID': lid, 'nStar': 0}, {'id': lid, 'mult': 1, 'free': True})
check(acc.get_attr(25, 3) > before, f'a stage clear adds pass exp (+{acc.get_attr(25, 3) - before})')

for api in ('OnlineCombineBattlePass_ClientRefresh', 'OnlineAssaultOpsBattlePass_ClientRefresh'):
    c, res = call(api)
    check(res == {}, f'{api} answered')

# another event: another season, fresh progress
events.select(28)
subprocess.run([sys.executable, os.path.join(HERE, '..', 'tools', 'build_event_pak.py'),
                '--settings', os.path.join(ROOT, 'research', 'gamedata', 'v36', 'Game', 'Content', 'Settings'), '--game', work],
               capture_output=True, text=True, env=dict(os.environ, SNOWPEAK_KEYS=os.path.join(ROOT, 'research', 'gamedata')))
for f in (gamedata.table, gamedata.by_id, gamedata.by_id_gdpl):
    f.cache_clear()
c, res = call('BattlePassLogic_ClientRefresh')
check(acc.get_attr(25, 1) != 21 and acc.get_attr(25, 3) == 0, f'event 28: season {acc.get_attr(25, 1)}, fresh progress')
# event 28's currency missions: "obtain N" counts grants, "use N" counts spending (quests.item_event)
from snowpeak import quests, rewards
quests.resets(Ctx())
gain = next((i, r) for i, r in quests._dlc().items() if r.get('Type') == 3 and r.get('Param') == [5, 29, 13, 2])
use = next((i, r) for i, r in quests._dlc().items() if r.get('Type') == 5 and r.get('Param') == [5, 29, 13, 1])
act = {(g, i) for g, i, r, _ in quests.active()}
for i, _ in (gain, use):
    quests._put(Ctx(), quests.G_DLC, i, 0, False)
rewards.grant(Ctx(), (5, 29, 13, 2), 150); rewards.grant(Ctx(), (5, 29, 13, 1), 200)
rewards.take(Ctx(), (5, 29, 13, 1), 120)
check((quests.G_DLC, gain[0]) in act and quests.get(acc, quests.G_DLC, gain[0])[0] == 150 and quests.get(acc, quests.G_DLC, use[0])[0] == 120,
      f'event missions: obtained 150 of {gain[1]["Param"]}, used 120 of {use[1]["Param"]}')
print('FAILED' if fails else 'ALL PASSED (battlepass)', fails)
sys.exit(1 if fails else 0)
