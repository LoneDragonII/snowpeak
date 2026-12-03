"""Rotation tests (weekly Boss Challenge, challenge tower) on a temporary copy of an account file, in a temp data folder.
usage: python tests/test_bosspvp.py <account.json>
"""
import json, os, shutil, sys, tempfile
os.environ['SNOWPEAK_DATA'] = tempfile.mkdtemp()
cfg = os.path.join(os.environ['SNOWPEAK_DATA'], 'config.json')
os.environ['SNOWPEAK_CONFIG'] = cfg
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from snowpeak import bosspvp, clock, gamedata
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
def at(stamp):
    clock.set_offset(clock.parse(stamp) - int(__import__('time').time()))

ids = bosspvp.pool()
rows = gamedata.by_id('challenge/bosspvp/boss_challenge')
check(len(ids) >= 100 and 1 not in ids and all(len(bosspvp.boss_ids(rows[i])) == 2 for i in ids),
      f'pool: {len(ids)} two-boss periods, the 43-boss first season left out')

n = len(ids)
picks = [bosspvp.pick(w, ids) for w in range(0, 3 * n)]
check(all(sorted(picks[c * n:(c + 1) * n]) == sorted(ids) for c in range(3)), 'every cycle shows every period once')
check(all(picks[i] != picks[i + 1] for i in range(len(picks) - 1)), 'never the same period two weeks in a row')
check(picks[:20] != sorted(picks[:20]) and picks[:n] != picks[n:2 * n], 'order is shuffled and differs per cycle')
check([bosspvp.pick(w, ids) for w in range(0, 50)] == picks[:50], 'the same order every launch')

at('203001091200')
row, key, a, b = bosspvp.current()
check(row is not None and a <= clock.now() < b and b - a == 7 * 86400 and clock.local(a).tm_wday == 0
      and clock.local(a).tm_hour == 4, f'2030: open period {row and row["ID"]} from Monday 04:00 for a week')
_, op = call('BossPvpLogic_GetOpenID', {})
tc = op.get('tbTimeCfg') or []
check(op.get('nID') == row['ID'] and len(tc) == max(rows) and tc[row['ID'] - 1] == {'nStartTime': a, 'nEndTime': b}
      and sum(1 for x in tc if x['nStartTime']) == 1, 'GetOpenID: the week\'s period gets this week\'s dates, no other is open')
json.dumps(op)

b1 = bosspvp.boss_ids(row)[0]
team = (acc.p.get('Solutions') or [{}])[0]
call('BossPvpLogic_EnterLevel', {'nID': b1, 'nDifficulty': 1, 'nTeamID': team.get('Index', 1)})
from snowpeak import quests
q48 = [(g, i, r) for g, i, r, _ in quests.active() if r.get('Type') == bosspvp.T_CLEAR]
for g, i, r in q48: quests._put(Ctx(), g, i, 0, False)
_, st = call('BossPvpLogic_LevelSettlement', {'nID': b1, 'nDiff': 1, 'nTime': 95, 'ResidueTime': 0})
check(all(quests.get(acc, g, i)[0] == (1 if not r.get('Param') or int(r['Param'][0]) <= 1 else 0) for g, i, r in q48),
      f'a difficulty-1 clear counts only the missions for difficulty 1 or any ({len(q48)} active)')
base = bosspvp.SUB * b1 + bosspvp.BASE
check(st.get('nScore', 0) > 0 and bosspvp._get(Ctx(), base + 6) == 1, f'a clear this week counts ({st})')

at('203001161200')
row2, key2, _, _ = bosspvp.current()
_, op2 = call('BossPvpLogic_GetOpenID', {})
check(key2 == key + 1 and op2['nID'] == row2['ID'] and row2['ID'] != row['ID'], f'next week: period {row2["ID"]}')
check(bosspvp._get(Ctx(), base + 6) == 0 and bosspvp._get(Ctx(), bosspvp.S_WEEK) == key2, 'records reset with the week')
check(SESSION.get('bosspvp_rank_award'), f'last week score paid the rank-1 ranking reward {SESSION.get("bosspvp_rank_award")}')
check(bosspvp._get(Ctx(), bosspvp.S_NUM) > 0, 'attempts refilled')

same = next((w for w in range(key2 + 1, key2 + 3 * n) if bosspvp.pick(w, ids) == row2['ID']), None)
c = Ctx(); bosspvp._set(c, base + 6, 3)
w0 = bosspvp.clock.parse(bosspvp.ANCHOR)
clock.set_offset(w0 + same * 7 * 86400 + 3600 - int(__import__('time').time()))
call('BossPvpLogic_GetOpenID', {})
check(bosspvp._get(Ctx(), base + 6) == 0, 'the same period in a later week starts with fresh records')

open(cfg, 'w').write(json.dumps({'boss_rotation': 'official'}))
at('202612021200')
_, op3 = call('BossPvpLogic_GetOpenID', {})
check(op3.get('nID') == 154 and 'tbTimeCfg' not in op3, f'official mode: the table\'s period 154 on 2026-12-02 ({op3})')
at('202701101200')
_, op4 = call('BossPvpLogic_GetOpenID', {})
check(op4 == {}, 'official mode: nothing open after the last period')
os.remove(cfg)
clock.set_offset(0)

from snowpeak import climbtowerlogic as CT
at('202612020000')
check(CT.period()['ID'] == 83, 'tower: the official period 83 on 2026-12-02')
seen = []
for s in ('202701010500', '202701160500', '202702010500', '202702160500'):
    at(s); r = CT.period(); seen.append(r['ID'])
    check(clock.parse(r['StartTime']) <= clock.now() < clock.parse(r['EndTime']) and r.get('Level1'), f'tower after the service, {s}: period {r["ID"]}')
check(all(seen[i] != seen[i + 1] for i in range(3)), 'tower: a different period every half month')
at('202702010500')
_, cc = call('ClimbTowerLogic_CheckCycleLevel', {})
check(cc.get('timeID') == seen[2] and cc['cfg']['nEndTime'] == clock.parse('202702160400'), f'tower cycle check sends the half month ({cc})')
clock.set_offset(0)

import types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import gameserver
from snowpeak import pb
acc.set_str_attr(51, 10 * 3 + 100 + 4, '1234')
srv, conn = gameserver.Server.__new__(gameserver.Server), types.SimpleNamespace(account=acc)
q = pb.encode({'n': 'BossChallenge_Rank1'}, {1: ('n', 's', None)})
lst = pb.decode(srv.dispatch(conn, 51, q)[0][39:], {1: ('RankName', 's', None), 2: ('List', 'rm', {1: ('MemberName', 's', None), 2: ('Score', 'u', None), 3: ('Info', 's', None)})})
me = pb.decode(srv.dispatch(conn, 53, q)[0][39:], {1: ('Score', 'u', None), 2: ('Rank', 'u', None), 3: ('Sum', 'u', None)})
check(lst.get('RankName') == 'BossChallenge_Rank1' and lst['List'][0]['Score'] >= 1234, f'ranking list answered ({lst})')
check(me.get('Rank') == 1 and me.get('Score') == lst['List'][0]['Score'], f'own rank answered: 1st ({me})')

print('ALL PASS' if not fails else f'{fails} FAILED')
sys.exit(1 if fails else 0)
