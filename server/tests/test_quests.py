"""Quest system tests (daily tasks, event missions, pass missions, resets, shop restocks) on a temporary copy of an
account file, in a temp data folder, with the event pak for event 33 built into a temporary "work" folder.
usage: python tests/test_quests.py <account.json>   (no -I: the event pak tool needs the user's Python packages)
"""
import json, os, shutil, subprocess, sys, tempfile
os.environ['SNOWPEAK_DATA'] = tempfile.mkdtemp()
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
sys.path.insert(0, os.path.join(HERE, '..'))
from snowpeak import battlepass, events, gamedata, quests, rewards, shops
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
r = subprocess.run([sys.executable, os.path.join(HERE, '..', 'tools', 'build_event_pak.py'), '--settings',
                    os.path.join(ROOT, 'research', 'gamedata', 'v36', 'Game', 'Content', 'Settings'), '--game', work],
                   capture_output=True, text=True, env=dict(os.environ, SNOWPEAK_KEYS=os.path.join(ROOT, 'research', 'gamedata')))
check(r.returncode == 0, 'event pak for event 33 built')
for f in (gamedata.table, gamedata.by_id, gamedata.by_id_gdpl):
    f.cache_clear()
events.on_login(acc, log=lambda *a: None)

act = quests.active()
kinds = {g for g, *_ in act}
dlc_ids = [i for g, i, r, _ in act if g == quests.G_DLC]
check(kinds >= {2, 7, 14} and dlc_ids, f'active quests: {len(act)} (event missions {len(dlc_ids)}, pass missions and daily tasks too)')

pre = {(g, i): quests.get(acc, g, i) for g, i, r, ref in act}
c = Ctx(); quests.on_login(c)
login_q = [(g, i) for g, i, r, _ in act if r.get('Type') == 11]
check(login_q and all(quests.get(acc, g, i)[0] >= 1 for g, i in login_q), f'a new day counts a login for {len(login_q)} login quests')
untracked = [(g, i, r) for g, i, r, ref in act if g == quests.G_DLC and r.get('Type') not in quests.TRACKED and ref]
check(untracked and all(quests.get(acc, g, i)[0] >= quests._check_value(r) for g, i, r in untracked),
      f'{len(untracked)} daily/weekly event missions the server cannot count are shown as done')
once = [(g, i, r) for g, i, r, ref in act if g in (quests.G_DLC, quests.G_QUEST) and r.get('Type') not in quests.TRACKED and not ref]
done_once = [x for x in once if quests.get(acc, x[0], x[1])[0] >= quests._check_value(x[2]) > pre[(x[0], x[1])][0]]
check(once and 0 < len(done_once) <= 3, f'one-time untracked quests paced: {len(done_once)} of {len(once)} done on day 1')
day_tasks = [(g, i, r) for g, i, r, ref in act if g == quests.G_ACH and r.get('Group') == 1]
check(day_tasks and all(r.get('Type') in quests.TRACKED or quests.get(acc, g, i)[0] >= quests._check_value(r) for g, i, r in day_tasks),
      f'{len(day_tasks)} daily tasks: untracked ones done')

# stamina counts for "consume Presence"
stam = [(g, i) for g, i, r, _ in act if r.get('Type') == 4 and g == quests.G_ACH and r.get('Group') == 1]
before = {k: quests.get(acc, *k)[0] for k in stam}
rewards.set_vigor(Ctx(), 500); rewards.spend_vigor(Ctx(), 40)
check(stam and all(quests.get(acc, *k)[0] == before[k] + 40 for k in stam), 'spending 40 stamina counts for the daily stamina tasks')

# claiming: an event mission, a daily task (+ daily points), the daily point reward, pass missions
g, i, r = untracked[0]
c, res = call('AchievementDLC_GetReward', {'nId': i})
check(quests.get(acc, g, i)[1] == 1 and isinstance(res.get('tbRewards'), list), f'event mission {i} claimed: {res["tbRewards"][:2]}')
c, res = call('AchievementDLC_GetReward', {'nId': i})
check(res.get('tbRewards') == [], 'not twice')
done_daily = [i for g, i, r in day_tasks if quests.get(acc, g, i)[0] >= quests._check_value(r) and not quests.get(acc, g, i)[1]]
pts0 = acc.get_attr(8, 1)
c, res = call('Achievement_QuickGetReward', {'tbIdList': done_daily, 'nType': 1})
check(done_daily and acc.get_attr(8, 1) > pts0, f'daily tasks claimed, daily points {pts0} -> {acc.get_attr(8, 1)}')
c, res = call('AchievementPoint_GetReward', {'nGroup': 1, 'nIndex': 1})
check(res.get('tbRewards') and acc.get_attr(8, 10) == 1, 'first daily point reward claimed')
daily, weekly, normal = quests.bp_lists()
call('BattlePassLogic_ClientRefresh')
exp0 = acc.get_attr(25, 3)
c, res = call('BattlePassLogic_QuickGetReward', {'tbIdList': sorted(daily | weekly | normal)})
check(res.get('tbAwards') and acc.get_attr(25, 3) > exp0, f'pass missions claimed: pass exp {exp0} -> {acc.get_attr(25, 3)}')

# a new day: daily quests and points reset, weekly not (same week), login counts again
st = json.load(open(quests.STATE, encoding='utf-8')); me = st[str(acc.p['Pid'])]
me['quest_day'] -= 1; json.dump(st, open(quests.STATE, 'w', encoding='utf-8'))
dg, di, dr = day_tasks[0]
quests.on_login(Ctx())
check(acc.get_attr(8, 1) == 0 and acc.get_attr(8, 10) == 0, 'new day: daily points and point rewards reset')
check(quests.get(acc, dg, di)[1] == 0, 'new day: daily task claimable again')

# shop restock: a daily-limited goods bought "yesterday" is available again
goods = next(x for x in gamedata.table('shop/goods') if x.get('LimitType') == 1)
key = shops.GOODS_START + goods['GoodsId']
acc.set_str_attr(shops.GID, key, json.dumps({'buynum': 3, 'p': shops.period(1) - 1}))
shops.restock(Ctx())
check(json.loads(acc.get_str_attr(shops.GID, key))['buynum'] == 0, f'daily goods {goods["GoodsId"]} restocked on a new day')
acc.set_str_attr(shops.GID, key, json.dumps({'buynum': 3, 'p': shops.period(1)}))
shops.restock(Ctx())
check(json.loads(acc.get_str_attr(shops.GID, key))['buynum'] == 3, 'same day: still bought')
# "finish all of these" quests (type 62) count their claimed Param quests
qq = quests._quest()
par = next(i for i, r in qq.items() if r.get('Type') == quests.T_SUBQUESTS and len(r.get('Param') or []) == r.get('CheckValue'))
subs = qq[par]['Param']
for s in subs + [par]:
    quests._put(Ctx(), quests.G_QUEST, s, 0, False)
for s in subs:
    quests._put(Ctx(), quests.G_QUEST, s, int(qq[s].get('CheckValue') or 1), False)
    quests._claim(Ctx(), quests.G_QUEST, s, qq[s])
check(quests.get(acc, quests.G_QUEST, par) == (len(subs), False), f'quest {par}: {len(subs)} claimed sub-quests counted, ready to claim')
c, r = call('AchievementExtend_WeeklyRedDot', {'tbList': [201, 5]})
check(r == {} and acc.get_attr(8, 201) == 1 and acc.get_attr(8, 5) == quests.get(acc, 8, 5)[0] * 2 + quests.get(acc, 8, 5)[1],
      'weekly task marker 201 saved (group 8), ids outside 200-299 ignored')
before = acc.get_attr(111, 3)
c, r = call('AchievementExtend_RefreshPopFlag', {'tbList': [61, 62]})
check(r == {} and acc.get_attr(111, 3) == before | 6 and c.sync.custom, 'task pop-ups 61/62 marked shown (group 111 sid 3 bits 1-2) and synced')
print('FAILED' if fails else 'ALL PASSED (quests)', fails)
sys.exit(1 if fails else 0)
