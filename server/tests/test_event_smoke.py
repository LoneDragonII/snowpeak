"""Event smoke test: for every event (or the ones given), build its event pak into a temporary "work" folder, log in
and play through what the server can check without the game: the hub opens, every level of the event's chapters
enters and settles (story, side and rerun stages), the star rewards, the trial stages, the event shops' goods lists
and a purchase, the open checks of the hub's features (FEATURE_CHECKS), the Defense act (difficulty, a run, rewards). Reports every call that raised or refused, per event.
Runs on a temporary copy of an account file, in a temp data folder.
usage: python -I tests/test_event_smoke.py <account.json> [event ...]
"""
import os, shutil, subprocess, sys, tempfile, traceback
os.environ['SNOWPEAK_DATA'] = tempfile.mkdtemp()
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
sys.path.insert(0, os.path.join(HERE, '..'))
from snowpeak import clock, events, gamedata, rewards
from snowpeak.account import Account, Sync
from snowpeak.handlers import HANDLERS
SETTINGS = os.path.join(ROOT, 'research', 'gamedata', 'v36', 'Game', 'Content', 'Settings')
src = sys.argv[1]
wanted = [int(x) for x in sys.argv[2:]] or sorted(events.events())
fails = 0
SESSION = {}
EXPECTED = {'tip.NotEnoughItem'}
FEATURE_CHECKS = {'Mow': 'AlienDefense_CheckOpenAct', 'Bagrogue': 'BagRogue_CheckOpenAct', 'Richmen': 'RichmanLogic_CheckOpenAct',
                  'Dark': 'DarkZone_CheckOpenAct', 'Celebrate': 'StarWish_CheckOpenAct', 'Farmwar': 'FarmWarLogic_CheckActOpen',
                  'Rogue': 'Rogue3D_CheckOpenAct', 'Teamboss': 'SeasonBoss_CheckOpen', 'Vircapture': 'VirCapture_CheckOpenAct',
                  'Worldboss': 'WorldBossLogic_CheckOpen'}

def fresh():
    tmp = os.path.join(tempfile.mkdtemp(), 'acc.json'); shutil.copy(src, tmp)
    return Account.load(tmp)

class Ctx:
    def __init__(self, acc): self.account, self.session, self.sync, self.lineups, self.dirty, self.reply_api = acc, SESSION, Sync(), [], False, None

def run(acc, problems, api, a=None):
    try:
        r = HANDLERS[api](Ctx(acc), a)
    except Exception as ex:
        problems.append(f'{api} {str(a)[:80]} raised {type(ex).__name__}: {ex} @ {traceback.extract_tb(ex.__traceback__)[-1].lineno}')
        return None
    if isinstance(r, dict) and (r.get('sErr') or r.get('Error')) and r.get('sErr') not in EXPECTED:
        problems.append(f'{api} {str(a)[:80]} refused: {r.get("sErr") or r.get("Error")}')
    return r

work = os.path.join(tempfile.mkdtemp(), 'work', 'game')
os.makedirs(os.path.join(work, 'Game', 'Content', 'Paks', 'mods'))
for eid in wanted:
    if eid in events.no_hub():
        print(f'event {eid}: skipped (no hub without the legacy pak)')
        continue
    events.select(eid)
    r = subprocess.run([sys.executable, os.path.join(HERE, '..', 'tools', 'build_event_pak.py'), '--settings', SETTINGS,
                        '--game', work], capture_output=True, text=True)
    for f in (gamedata.table, gamedata.by_id, gamedata.by_id_gdpl):
        f.cache_clear()
    acc, problems = fresh(), []
    rewards.add_vigor(Ctx(acc), 100000) if hasattr(rewards, 'add_vigor') else None
    events.on_login(acc, log=lambda *x: None)
    from snowpeak import quests
    one_time = [(g, i) for g, i, r, ref in quests.active() if not ref and g == quests.G_DLC]
    for g, i in one_time:
        acc.set_attr(g, i, 3)
    cleared = quests.replay_reset(Ctx(acc))
    if one_time and any(acc.get_attr(g, i) for g, i in one_time):
        problems.append(f'replay: {sum(1 for g, i in one_time if acc.get_attr(g, i))} of {len(one_time)} event missions still claimed after the replay reset')
    if quests.replay_reset(Ctx(acc)):
        problems.append('replay: the reset ran twice for the same choice')
    row = events.events().get(eid) or {}
    op = run(acc, problems, 'DLCLogic_CheckOpenAct', {})
    if not (op or {}).get('bOpen'):
        problems.append(f'hub closed: {op}')
    chapters = [c for c in gamedata.table('dlc/dlc1/chapter/chapter') if str(c.get('DLCID')) == str(eid)]
    nlv = 0
    for c in chapters:
        for lid in c.get('Level') or []:
            lid = int(lid[0] if isinstance(lid, list) else lid)
            e = run(acc, problems, 'DLC_Chapter_EnterLevel', {'nID': lid, 'bFree': True, 'nChapterID': c['ID'], 'nTeamID': 1})
            if e and e.get('nSeed'):
                run(acc, problems, 'DLC_Chapter_LevelSettlement', {'nID': lid, 'nStar': 7, 'nSeed': e['nSeed'], 'nTime': 60})
                nlv += 1
        tiers = c.get('StarAward') or []
        if tiers:
            run(acc, problems, 'DLC_Chapter_STAR_AWARD', [[c['ID'], i] for i in range(1, len(tiers) + 1)])
    for act in row.get('TryID') or []:
        run(acc, problems, 'GachaTry_EnterLevel', {'nActId': act, 'nGirlIdx': 1})
        run(acc, problems, 'GachaTry_LevelSettlement', {'nActId': act, 'nGirlIdx': 1})
        run(acc, problems, 'GacheTry_GetAlreadyPassedAward', {'nActId': act})
    ngoods = 0
    acc.set_attr(1, 5, 10 ** 6)
    for sid in row.get('ShopID') or []:
        gl = run(acc, problems, 'ShopLogic_GetGoodsList', {'nShopId': sid}) or {}
        goods = [g for g in gamedata.table('dlc/dlc_goods') if g.get('ShopId') == sid or g.get('ShopID') == sid]
        ngoods += len(goods)
        if goods:
            run(acc, problems, 'ShopLogic_BuyGoods', {'nGoodsId': goods[0].get('ID') or goods[0].get('GoodsId'), 'nCount': 1, 'nShopId': sid})
    sys.path.insert(0, os.path.join(HERE, '..', 'tools'))
    import build_event_pak
    raw = open(os.path.join(SETTINGS, 'dlc', 'dlc_activities.txt'), encoding='utf-8-sig').read().splitlines()
    dhdr = raw[1].split('	')
    erow = next((l.split('	') for l in raw[2:] if l.split('	')[0].strip() == str(eid)), [])
    checked = []
    for k, v in sorted(build_event_pak.func_ids(dhdr, erow).items()):
        api = 'ChessLogic_CheckOpenAct' if k.startswith('Richmen#') else FEATURE_CHECKS.get(k.split('#')[0])
        if not api:
            continue
        r = run(acc, problems, api, {'nId': v, 'nActId': v, 'nID': v, 'nSeasonId': v})
        checked.append(f'{k}={str(r)[:40]}')
        if isinstance(r, dict) and (r.get('bOpen') is False or r == {}):
            problems.append(f'{k} {v}: {api} says closed ({r})')
    ob = run(acc, problems, 'OnlineBoss_CheckOpenAct', {})
    if isinstance(ob, dict) and ob.get('bOpen'):
        first, claimed = ob['tbLevel'][0][0], acc.get_attr(120, 2) & 2
        run(acc, problems, 'OnlineBoss_EnterLevel', {'nID': first, 'nTeamID': 1})
        run(acc, problems, 'Chapter_DealLevelSettlement', {'sCmd': 'OnlineBoss_LevelSettlement',
            'tbParam': {'nID': first, 'nAllDamage': 10 ** 9, 'bSuccess': True}})
        aw = run(acc, problems, 'OnlineBoss_DamageAward', {'tbIdList': [1]})
        checked.append(f"OnlineBoss={ob.get('nId')} levels {len(ob['tbLevel'])} award {aw}")
        if not claimed and not (aw or {}).get('tbAwardList'):
            problems.append(f'OnlineBoss {ob.get("nId")}: no damage award after a full-damage clear ({aw})')
        for lid, *_ in ob['tbLevel']:
            run(acc, problems, 'Chapter_DealLevelSettlement', {'sCmd': 'OnlineBoss_LevelSettlement',
                'tbParam': {'nID': lid, 'nAllDamage': 10 ** 9, 'bSuccess': True}})
        ids = [r['Id'] for r in gamedata.table('dlc/onlineboss/reward') if r.get('ActId') == ob.get('nId')]
        run(acc, problems, 'OnlineBoss_DamageAward', {'tbIdList': ids})
        left = [i for i in ids if not acc.get_attr(120, 2) >> i & 1]
        if left:
            problems.append(f'OnlineBoss {ob.get("nId")}: damage rewards {left} out of reach with every solo level at its cap')
    d = run(acc, problems, 'DefendLogic_CheckOpenAct', {})
    if d is not None and (d.get('bOpen') or d.get('nId') or d.get('nActId')):
        run(acc, problems, 'DefendLogic_SelectDiff', {'nDiffId': 1})
        en = run(acc, problems, 'DefendLogic_EnterLevel', {'nDiff': 1, 'nTeamID': 1})
        from snowpeak import quests
        pts = [(g, i) for g, i, r, _ in quests.active() if r.get('Type') == 206 and not quests.get(acc, g, i)[1]]
        before = {k: quests.get(acc, *k)[0] for k in pts}
        run(acc, problems, 'DefendLogic_LevelSettlement', {'nWave': 3, 'nScore': 100, 'bSuccess': True, 'nDiff': 1, 'nMaxMultiKill': 5})
        if any(quests.get(acc, *k)[0] != before[k] + 100 for k in pts):
            problems.append(f'Defense points missions did not count the run: {pts}')
        run(acc, problems, 'DefendLogic_GetReward', {})
    status = 'OK' if not problems else f'{len(problems)} PROBLEMS'
    print(f'event {eid}: {len(chapters)} chapters, {nlv} levels played, {len(row.get("TryID") or [])} trials, '
          f'{len(row.get("ShopID") or [])} shops ({ngoods} goods), features {checked}: {status}')
    for p in problems:
        print('   ', p)
    fails += 1 if problems else 0
events.select(None)
clock.set_offset(0)
print('ALL PASS' if not fails else f'{fails} EVENTS WITH PROBLEMS')
sys.exit(1 if fails else 0)
