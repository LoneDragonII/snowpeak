"""Exercise stage handlers on a temporary copy of an account file (the original is not modified).
usage: python -I tests/test_stages.py <account.json>
"""
import json, os, shutil, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from snowpeak.account import Account, Sync
from snowpeak.handlers import HANDLERS

tmp = os.path.join(tempfile.mkdtemp(), 'acc.json')
shutil.copy(sys.argv[1], tmp)
acc = Account.load(tmp)
session = {}

class Ctx:
    def __init__(self):
        self.account, self.session, self.sync, self.lineups, self.dirty = acc, session, Sync(), [], False

def call(name, args):
    c = Ctx(); r = HANDLERS[name](c, args)
    print(f'{name}: result={json.dumps(r)[:300]}')
    print(f'   sync: items={[(i["Id"], i["Template"] & 0xffff, i.get("Count")) for i in c.sync.items.values()][:8]} '
          f'attrs={c.sync.custom} core={c.sync.core} dirty={c.dirty}')
    return r

p = acc.p
print('before: vigor', p.get('Vigor'), 'level', p.get('Level'), 'exp', p.get('Exp'))
r = call('Daily_EnterLevel', {'nID': 8, 'nChapterID': 11, 'nLevelID': 295, 'nTeamID': 29, 'nMultiple': 1})
call('Chapter_DealLevelSettlement', {'sCmd': 'Daily_LevelSettlement', 'tbParam': {'nID': 295, 'nSeed': r.get('nSeed')}})
call('Daily_LevelMoppingUp', {'nLevelID': 295, 'nID': 8, 'nMultiple': 2, 'nTeamID': 29, 'nChapterID': 11})
print('after: vigor', p.get('Vigor'), 'level', p.get('Level'), 'exp', p.get('Exp'))

# main story: replay level 10101 (already cleared on most accounts) and a never-cleared level if any
from snowpeak import gamedata
lv_ids = [r['ID'] for r in gamedata.table('chapter/level')]
cleared = [l for l in lv_ids if acc.get_attr(22, l) > 0]
uncleared = [l for l in lv_ids if acc.get_attr(22, l) == 0 and gamedata.by_id('chapter/level')[l].get('FirstDropID')]
print('chapter levels cleared:', len(cleared), 'uncleared with first-clear drops:', len(uncleared))
for lid in ([cleared[0]] if cleared else []) + uncleared[:1]:
    before = acc.get_attr(22, lid)
    r = call('Chapter_EnterLevel', {'nID': lid, 'nTeamID': 1, 'nMultiple': 1, 'bFree': True})
    r = call('Chapter_DealLevelSettlement', {'sCmd': 'Chapter_LevelSettlement', 'tbParam': {'nID': lid, 'nSeed': r.get('nSeed'), 'nStar': 7}})
    assert acc.get_attr(22, lid) == before + 1, 'pass count increments'
    assert acc.get_attr(21, lid) & 0x107 == 0x107, 'stars + first-clear bit set'
    assert bool(r['tbParam'][0]) == (before == 0) or not gamedata.by_id('chapter/level')[lid].get('FirstDropID'), 'first-clear drop only on first clear'
    print(f'  level {lid}: passes {before}->{acc.get_attr(22, lid)}, first-clear awards {r["tbParam"][0]}')
print('chapter tests passed')
