"""Returning-player event tests: event 28's period (event pak built into a temporary "work" folder), on a temporary
copy of an account file, in a temp data folder.
usage: python -I tests/test_playerreturn.py <account.json>
"""
import os, shutil, subprocess, sys, tempfile
os.environ['SNOWPEAK_DATA'] = tempfile.mkdtemp()
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
sys.path.insert(0, os.path.join(HERE, '..'))
from snowpeak import clock, events, gamedata, playerreturn as PR, quests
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
events.select(28)
r = subprocess.run([sys.executable, os.path.join(HERE, '..', 'tools', 'build_event_pak.py'), '--settings',
                    os.path.join(ROOT, 'research', 'gamedata', 'v36', 'Game', 'Content', 'Settings'), '--game', work],
                   capture_output=True, text=True)
for f in (gamedata.table, gamedata.by_id, gamedata.by_id_gdpl):
    f.cache_clear()
check(PR.open_acts() == [288], f'event 28 opens its return activity 288 ({PR.open_acts()})')

acc.set_attr(0, PR.S_ACT, 0); acc.set_attr(0, PR.S_LAST, 0)
now = clock.now()
check(PR.on_login(Ctx(), previous_login=now - 3 * 86400) == 0, 'away 3 days: no return event')
aid = PR.on_login(Ctx(), previous_login=now - 20 * 86400)
check(aid == 288 and acc.get_attr(0, 15) == 288 and PR.running(Ctx()) == 288, 'away 20 days: return event 288 starts')
check(PR._get(Ctx(), aid, PR.D_SIGN) == 1, 'first sign-in day counted')
PR.on_login(Ctx(), previous_login=now)
check(PR._get(Ctx(), aid, PR.D_SIGN) == 1, 'the same day counts once')
PR.on_login(Ctx(), previous_login=now, now=now + 86400)
check(PR._get(Ctx(), aid, PR.D_SIGN) & 0xff == 2, 'next day: second sign-in day')

_, f1 = call('PlayerReturn_GetReward', {'nId': aid, 'nType': 1})
_, f2 = call('PlayerReturn_GetReward', {'nId': aid, 'nType': 1})
check(f1['tbRewards'] and f2.get('sErr'), f'welcome reward once ({len(f1["tbRewards"])} items)')
_, s1 = call('PlayerReturn_GetReward', {'nId': aid, 'nType': 2})
_, s2 = call('PlayerReturn_GetReward', {'nId': aid, 'nType': 2})
check(s1['tbRewards'] and not s2['tbRewards'] and PR._get(Ctx(), aid, PR.D_SIGN) >> 8 == 2, 'sign-in days 1-2 claimed once')

stages = PR._reward_conf(aid)['AchieveId']
q = quests._quest()
PR._set(Ctx(), aid, PR.D_START, PR._get(Ctx(), aid, PR.D_START) - 60)
sub = [i for i in stages[1] if q[i].get('Type') != PR.T_SUBQUESTS]
parent = next((i for i in stages[0] if q[i].get('Type') == PR.T_SUBQUESTS and set(q[i].get('Param') or []) == set(sub)), None)
for i in sub:
    quests._put(Ctx(), quests.G_QUEST, i, int(q[i].get('CheckValue') or 1), False)
_, m1 = call('PlayerReturn_GetReward', {'nId': aid, 'nType': 3, 'bQuick': True})
check(m1['tbRewards'] and sub and all(quests.get(acc, quests.G_QUEST, i)[1] for i in sub), f'quick claim: the first day of missions ({len(sub)})')
check(parent and quests.get(acc, quests.G_QUEST, parent)[1], f'their day quest {parent} (all of them claimed) paid in the same quick claim')
later = stages[3][0] if len(stages) > 3 else None
if later:
    quests._put(Ctx(), quests.G_QUEST, later, int(q[later].get('CheckValue') or 1), False)
    _, m2 = call('PlayerReturn_GetReward', {'nId': aid, 'nType': 3, 'missionId': later})
    check(not m2['tbRewards'], 'a later day\'s mission waits for its day')
check(acc.get_attr(0, 16) and PR.on_login(Ctx(), previous_login=now, now=now + 15 * 86400) == 0
      and not PR.running(Ctx(), now + 15 * 86400), 'over after 14 days; no new one right away')
events.select(None)
print('ALL PASS' if not fails else f'{fails} FAILED')
sys.exit(1 if fails else 0)
