"""Event selection tests (event pak + real clock, and the old virtual-clock mode) on a temporary copy of an account
file, in a temp data folder; the event pak is built into a temporary "work" folder.
usage: python -I tests/test_events.py <account.json>
"""
import os, shutil, subprocess, sys, tempfile, time
os.environ['SNOWPEAK_DATA'] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from snowpeak import clock, events, gamedata, rewards
from snowpeak.account import Account, Sync
from snowpeak.handlers import HANDLERS
assert events.DATA == os.environ['SNOWPEAK_DATA']
tmp = os.path.join(tempfile.mkdtemp(), 'acc.json'); shutil.copy(sys.argv[1], tmp)
acc = Account.load(tmp)
fails = 0
def check(c, m):
    global fails
    print(('PASS ' if c else 'FAIL ') + m); fails += 0 if c else 1
class Ctx:
    def __init__(self): self.account, self.session, self.sync, self.lineups, self.dirty, self.reply_api = acc, {}, Sync(), [], False, None

evs = events.events()
check(len(evs) == 24 and 1 in evs and 36 in evs, f'24 events in dlc/dlc_activities ({sorted(evs)})')
pushes = events.on_login(acc, log=lambda *a: None)
check(clock.offset() == 0 and acc.get_attr(15, 1) == 0, 'no selection: real time, no current event')
check(pushes[0][0] == 'DLC_SyncTime' and len(pushes[0][1]) == 24, 'DLC_SyncTime lists every event')
check(HANDLERS['DLCLogic_CheckOpenAct'](Ctx(), None) == {'bOpen': False}, 'hub closed without an event')

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
work = os.path.join(tempfile.mkdtemp(), 'work', 'game')
os.makedirs(os.path.join(work, 'Game', 'Content', 'Paks', 'mods'))
def build_event_pak():
    r = subprocess.run([sys.executable.replace('pythonw', 'python'), os.path.join(HERE, '..', 'tools', 'build_event_pak.py'),
                        '--settings', os.path.join(ROOT, 'research', 'gamedata', 'v36', 'Game', 'Content', 'Settings'),
                        '--game', work], capture_output=True, text=True,
                       env=dict(os.environ, SNOWPEAK_KEYS=os.path.join(ROOT, 'research', 'gamedata')))
    for f in (gamedata.table, gamedata.by_id, gamedata.by_id_gdpl):
        f.cache_clear()
    return r

for eid in (5, 28, 36):
    events.select(eid)
    r = build_event_pak()
    check(r.returncode == 0 and os.path.exists(os.path.join(work, 'Game', 'Content', 'Paks', 'mods', 'Patch_Snowpeak_Event-Universal_93_P.pak')),
          f'event {eid}: event pak built ({(r.stdout or r.stderr).strip().splitlines()[0][:90] if (r.stdout or r.stderr).strip() else ""})')
    events.on_login(acc, log=lambda *a: None)
    t = events.times(events.events()[eid]); now = clock.now()
    check(clock.offset() == 0 and t['nEnterStartTime'] <= now < t['nCloseEndTime'] and t['nCloseEndTime'] > now + 10 * 365 * 86400
          and acc.get_attr(15, 1) == eid, f'event {eid}: real time, open now and for years, current event set')
    check(HANDLERS['DLCLogic_CheckOpenAct'](Ctx(), None) == {'bOpen': True, 'nId': eid}, f'event {eid}: hub opens')
    other = next(i for i in (5, 28, 36) if i != eid)
    to = events.times(events.events()[other])
    check(not (to['nEnterStartTime'] <= now < to['nCloseEndTime']), f'event {eid}: another event ({other}) stays closed')
    check(acc.encode_login() and abs(acc.login['Timestamp'] - time.time()) <= 2, 'login timestamp = real now')
    mt = gamedata.table('dlc/dlc_mission_time')
    ended = [r['GroupID'] for r in mt if events.clock.parse(r.get('EndTime')) < time.time() - 4320000]
    mine = [r['GroupID'] for r in mt if events.clock.parse(r.get('EndTime')) > time.time() + 10 * 365 * 86400
            and events.clock.parse(r.get('StartTime')) < time.time()]
    check(mine and (not ended or max(ended) < min(mine)), f'event {eid}: its quest groups {mine[:3]}... load in the client (newest ended group {max(ended) if ended else None})')
since = events.selection() and __import__('json').load(open(events.PATH))['since']
events.select(36)
check(__import__('json').load(open(events.PATH))['since'] == since, 'reselecting the same event keeps its first day')

# switching back in time must not break stamina
acc.p['LastVigorTime'] = int(time.time()) + 10 ** 7; acc.p['Vigor'] = 0
events.select(5); events.on_login(acc, log=lambda *a: None)
v = rewards.vigor(Ctx())
check(v >= 0 and acc.p['LastVigorTime'] <= clock.now() + 1, f'stamina sane after the clock moved back (vigor {v})')
events.select(5, '2024-02-01 12:00'); events.on_login(acc, log=lambda *a: None)
check(time.strftime('%Y-%m-%d %H:%M', clock.local(clock.now())) == '2024-02-01 12:00', 'explicit date honoured')
if events.no_hub():
    try:
        events.select(1); ok = False
    except ValueError:
        ok = True
    check(ok, 'event 1 (screen removed from the game) is refused')
    events.select(3)
    check(events.selection()[0] == 31, 'event 3 runs as its official rerun inside event 31')
else:
    events.select(1)
    check(events.selection()[0] == 1, 'legacy pak installed: event 1 is selectable')
    events.select(3)
    check(events.selection()[0] == 3, 'legacy pak installed: event 3 runs as itself')
events.select(None); events.on_login(acc, log=lambda *a: None)
check(clock.offset() == 0, 'off again: real time')
build_event_pak()
for f in (gamedata.table, gamedata.by_id, gamedata.by_id_gdpl):
    f.cache_clear()
over = os.listdir(os.path.join(gamedata.OVERRIDES_EVENT, 'dlc', 'rogue3d')) if os.path.exists(gamedata.OVERRIDES_EVENT) else []
r3 = gamedata.by_id('dlc/rogue3d/server_04_timelist').get(1) or {}
check(over == ['server_04_timelist.json'] and clock.parse(r3.get('EndTime')) > clock.parse('209001010000')
      and all(clock.parse(r.get('EndTime')) < clock.parse('202701010000') for r in gamedata.table('dlc/dlc_activities') if r['ID'] == 2),
      'no event: only the permanent roguelike season outlives the service, no event re-dated')
print('FAILED' if fails else 'ALL PASSED (events)', fails)
sys.exit(1 if fails else 0)
