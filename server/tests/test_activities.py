"""Activity tests (sign-ins, flags, safe replies) on a temporary copy of an account file.
usage: python -I tests/test_activities.py <account.json>
"""
import os, shutil, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from snowpeak import activities, clock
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
def call(n, a):
    c = Ctx(); return c, HANDLERS[n](c, a)

short = activities.sign_rewards(81, 'short')
check(len(short) >= 7, f'activity 81 (event 5 login event) has {len(short)} sign-in days')
acc.set_attr(50, 814, 0); acc.set_attr(50, 815, 0)                   # today not claimed yet
before = acc.get_attr(50, 813)                                         # days already claimed (kept from the real save)
c, r = call('Activity_GetAward', {'nId': 81, 'nType': 2})
check(c.reply_api == 'ShortSign' and r['tbRewards'] == [list(x[:5]) for x in short[before + 1]], f'day {before + 1} claimed: {r}')
check(acc.get_attr(50, 813) == before + 1 and acc.get_attr(50, 814) == 2, 'claimed count +1, today claimed')
c, r = call('Activity_GetAward', {'nId': 81, 'nType': 2})
check(r.get('sErr') and not r['tbRewards'], 'a second claim the same day gives nothing')
clock.set_offset(clock.offset() + 86400)                               # next day
c, r = call('Activity_Refresh', {'nId': 81})
check(c.reply_api is False and acc.get_attr(50, 814) == 0, 'next day: refresh resets today')
c, r = call('Activity_GetAward', {'nId': 81, 'nType': 2})
check(r['tbRewards'] == [list(x[:5]) for x in short[before + 2]] and acc.get_attr(50, 813) == before + 2, f'day {before + 2} claimed')
clock.set_offset(0)
c, r = call('Activity_Flag', {'nId': 95, 'nType': 1})
check(c.reply_api is False and acc.get_attr(50, 951) & 2, 'flag bit saved, no reply')
c, r = call('Activity_GetAward', {'nId': 96, 'nType': 0})
check(c.reply_api == 'Activity_UpdateActiveWidget', 'other activity rewards still answer (no endless loading)')
print('FAILED' if fails else 'ALL PASSED (activities)', fails)
sys.exit(1 if fails else 0)
