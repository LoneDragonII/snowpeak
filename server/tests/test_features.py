"""Event feature tests (trial characters, Climb Tower, Girl Rush, Seven Days) on a temporary copy of an account file,
in a temp data folder. Calls the handlers directly; the client tables come from the extracted game files.
usage: python tests/test_features.py <account.json>
"""
import json, os, shutil, sys, tempfile
os.environ['SNOWPEAK_DATA'] = tempfile.mkdtemp()
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from snowpeak import activities, bagrogue, bosspvp, darkzone, profile, riki, supportpity, extramission, rogue3d_score, rogue3d_journey, rogue3d_lottery, vircapture_missions, rogue3d_uav, decrypt, rogue3d, rmol, worldboss, aliendefense, chess, extras, climbtowerlogic, levelmodes, dreamcard, fishing, vircapture, vircapture_build, farmwar, starwish, climbtower, gamedata, girlrush, nita, quests, rewards, sevenday, trials
from snowpeak.account import Account, Sync
from snowpeak.handlers import HANDLERS, GID_PASS
tmp = os.path.join(tempfile.mkdtemp(), 'acc.json'); shutil.copy(sys.argv[1], tmp)
acc = Account.load(tmp)
fails = 0
def check(c, m):
    global fails
    print(('PASS ' if c else 'FAIL ') + m); fails += 0 if c else 1
SESSION = {}                                       # one connection: the session lives across calls
class Ctx:
    def __init__(self): self.account, self.session, self.sync, self.lineups, self.dirty, self.reply_api = acc, SESSION, Sync(), [], False, None
def call(api, a=None):
    c = Ctx(); return c, HANDLERS[api](c, a)

# trial characters: activity 18 tries girls 3 and 4; first clear rewards once
act = 18; g = int(trials._act(act).get('GroupId') or 0)
acc.set_attr(g, 1, 0)
call('GachaTry_EnterLevel', {'nActId': act, 'nGirlIdx': 1})
_, r1 = call('GachaTry_LevelSettlement', {'nActId': act, 'nGirlIdx': 1})
_, r2 = call('GachaTry_LevelSettlement', {'nActId': act, 'nGirlIdx': 1})
check(r1 and not r2 and acc.get_attr(g, 1) == 2, f'trial stage: first clear rewarded once ({r1})')
_, r3 = call('GacheTry_GetAlreadyPassedAward', {'nActId': act})
check(len(r3['tbAwardList']) == 1 and acc.get_attr(g, 1) == 6, 'trial stage: claiming all gives the other girl once')

# Climb Tower: a cleared battle gives its stars, star rewards claim once
acc.set_attr(climbtower.GID, climbtower.S_ACT, 1)
for sid in range(climbtower.S_AWARD, climbtower.S_AWARD + 40): acc.set_attr(climbtower.GID, sid, 0)
lid = int(climbtower._battle(1).get('Level') or 0)
acc.set_attr(GID_PASS, lid, 0); acc.set_attr(21, lid, 0)
_, e = call('ClimbTower_EnterLevel', {'nId': 1})
_, s = call('ClimbTower_LevelSettlement', {'nId': 1, 'bSuccess': True, 'nStar': 0b111})
check(e.get('nSeed') and acc.get_attr(GID_PASS, lid) == 1 and climbtower._stars(Ctx()) >= 3, f'climb tower battle 1 cleared with 3 stars (first-clear award {len(s["tbAward"])})')
_, a1 = call('ClimbTower_Award', {'tbList': [1, 2]})
_, a2 = call('ClimbTower_Award', {'tbList': [1, 2]})
check(len(a1['tbAward']) == 2 and not a2['tbAward'], 'climb tower star rewards 1-2 claimed once')

# Girl Rush: loadout and rating bits, rewards by condition
lv = 8656
for l in {r['Level'] for r in gamedata.table('girlrush/girlrushaward')}: acc.set_attr(girlrush.GID, l, 0); acc.set_attr(GID_PASS, l, 0)
for i in range(1, 60): acc.set_attr(girlrush.GID_AWARD, i, 0)
call('GirlRush_SaveData', {'nLeveId': lv, 'nRoleId': 1201, 'nWeaponIdx': 1, 'nSkillIdx': 2, 'nFireModel': 0})
v = acc.get_attr(girlrush.GID, lv)
check(girlrush._bits(v, girlrush.ROLE) == 1201 and girlrush._bits(v, girlrush.WEAPON) == 1 and girlrush._bits(v, girlrush.SKILL) == 2, 'girl rush loadout saved in the client\'s bit layout')
_, g0 = call('GirlRush_GetAward', {'nIndex': -1})
check(not g0['tbAward'], 'girl rush: nothing to claim before a clear')
call('GirlRush_EnterLevel', {'nID': lv})
call('GirlRush_LevelSettlement', {'nID': lv, 'nScoreLevel': 3})
call('GirlRush_LevelSettlement', {'nID': lv, 'nScoreLevel': 2})
call('GirlRush_LevelSettlement', {'nID': lv, 'nScoreLevel': 4})
v = acc.get_attr(girlrush.GID, lv)
check(acc.get_attr(GID_PASS, lv) == 3 and girlrush._bits(v, girlrush.RATING) == 2 and girlrush._bits(v, girlrush.ROLE) == 1201, 'girl rush: 3 clears, best rating 2 kept, loadout untouched')
_, g1 = call('GirlRush_GetAward', {'nIndex': -1})
_, g2 = call('GirlRush_GetAward', {'nIndex': -1})
want = [r['Index'] for r in gamedata.table('girlrush/girlrushaward') if r['Level'] == lv and girlrush._met(Ctx(), r['Condition'])]
check(g1['tbAward'] and not g2['tbAward'] and all(acc.get_attr(girlrush.GID_AWARD, i) == 1 for i in want), f'girl rush: {len(want)} rewards of level {lv} claimed once')

# Seven Days: day counter, quest claims for unlocked days only, point rewards
act = 5
for pos in (1, 2, 3): acc.set_attr(sevenday.GID, sevenday._sid(act, pos), 0)
acc.set_attr(rewards.CURRENCY_GROUP, 11, 0)
for i in sevenday.quest_ids(): acc.set_attr(quests.G_QUEST, i, 0)
sevenday.on_login(Ctx()); sevenday.on_login(Ctx())
check(acc.get_attr(sevenday.GID, sevenday._sid(act, 1)) == 1, 'seven days: day 1 unlocked, once per day')
d = sevenday.days(act)
for i in d[1] + d[2]: acc.set_attr(quests.G_QUEST, i, 2 * 1000)     # done
c, r = call('Seven_day_getAchievementAward', {'actId': act, 'achievementId': d[2][0], 'index': 1})
check(quests.get(acc, quests.G_QUEST, d[2][0])[1] == 0 and c.reply_api == 'GetAchievementAwardRsp_SevenDay', 'seven days: a quest of a locked day cannot be claimed')
c, r = call('Seven_day_getAchievementAward', {'actId': act, 'achievementId': d[1][0], 'index': 1})
check(quests.get(acc, quests.G_QUEST, d[1][0])[1] == 1, 'seven days: a day 1 quest claimed')
c, allr = call('Seven_day_getAllRewardCanGet', {})
pts = acc.get_attr(rewards.CURRENCY_GROUP, 11)
need = {x['AwardId']: x['NeedPoint'] for x in gamedata.table('activity/seven_day/seven_day_awards') if x['ActId'] == act}
bits = acc.get_attr(sevenday.GID, sevenday._sid(act, 2))
check(pts > 0 and all(bool(bits >> i & 1) == (pts >= n) for i, n in need.items()) and c.reply_api == 'GetAllAwardRsp_SevenDay',
      f'seven days: claim-all took day 1 ({len(allr)} reward lists), {pts} points, point rewards up to that claimed')
check(all(quests.get(acc, quests.G_QUEST, i)[1] == 0 for i in d[2]), 'seven days: day 2 quests left for day 2')

# board game (event 27): saving a game, settlement into tree EX (capped), tree rewards once
for sid in range(1, 60): acc.set_attr(nita.GID, sid, 0)
c, r = call('NitaMonolopy_DumpGame', {'sGameData': '{"CurMap":1}', 'tbCellData': {'0': '{"a":1}', '3': '{"b":2}'}, 'nUniqueNum': 7})
check(r == {'nUniqueNum': 7} and acc.get_str_attr(nita.STR_GID, 1) == '{"CurMap":1}' and acc.get_str_attr(nita.STR_GID, 13) == '{"b":2}', 'nita: a game in progress is saved (game + cells)')
call('NitaMonolopy_DumpGame', {'sGameData': '{}', 'tbCellData': ['{"c":1}'], 'nUniqueNum': 8})
check(acc.get_str_attr(nita.STR_GID, 11) == '{"c":1}', 'nita: cell data sent as a list is saved too')
_, r = call('NitaMonolopy_GameSettlement', {'nMoney': 25000})
check(r == {'nMoney': 25000, 'nEX': 25000} and acc.get_attr(nita.GID, 1) == 25000 and acc.get_attr(nita.GID, 2) == 1 and acc.get_str_attr(nita.STR_GID, 1) == '' and not acc.get_str_attr(nita.STR_GID, 13),
      'nita: settlement gives tree EX, counts the game and clears the saved game')
_, r = call('NitaMonolopy_GameSettlement', {'nMoney': 10 ** 7})
check(acc.get_attr(nita.GID, 1) == nita.max_ex(), f'nita: tree EX capped at {nita.max_ex()}')
acc.set_attr(nita.GID, 1, 25000)
_, r1 = call('NitaMonolopy_GetTreeAward', {'nTreeIdx': 2})
_, r2 = call('NitaMonolopy_GetTreeAward', {'nTreeIdx': 2})
_, r3 = call('NitaMonolopy_GetTreeAward', {'nTreeIdx': 4})
check(r1 == {'nTreeIdx': 2} and r2.get('sErr') and r3.get('sErr'), 'nita: tree reward 2 (10000 EX) once, 4 (30000 EX) locked')
_, ra = call('NitaMonolopy_GetAllTreeAward', {})
check(ra['tbTreeIdx'] == [3] and ra['tbRewards'], 'nita: claim all takes the reached one left (3)')

# Alien Defense (season 3): unlocks, team, kills, per-partner clears, endless score, score rewards, skills
for sid in range(1, 700): acc.set_attr(aliendefense.GID, sid, 0)
acc.set_attr(aliendefense.GID, aliendefense.S_ACT, 3)
c = Ctx(); aliendefense.refresh_unlocks(c)
pals = aliendefense._pals(3)
free = [i for i, r in pals.items() if not r.get('Condition') and r.get('Pal_Type') != 3]
check(free and all(aliendefense.unlocked(c, aliendefense.PAL, i, 1) for i in free), f'alien: partners without conditions unlocked ({free})')
row = aliendefense._season_row(c); first = row['LevelList'][0][0]
for l in aliendefense._levels(row): acc.set_attr(GID_PASS, l, 0)
call('AlienDefense_SaveFightPal', {'tbPalIdx': [free[0]]})
girls = aliendefense._girls(3); g1 = next(i for i, r in girls.items() if r.get('Condition') == [1, first, 1])
_, e = call('AlienDefense_EnterLevel', {'nID': first})
_, s = call('AlienDefense_LevelSettlement', {'nID': first, 'nSeed': e['nSeed'], 'tbKillInfo': {str(free[0]): 40}})
check(acc.get_attr(GID_PASS, first) == 1 and aliendefense.passes_with(Ctx(), aliendefense.PAL, first, free[0]) == 1 and aliendefense.kills(Ctx(), aliendefense.PAL, free[0], 1) == 40,
      'alien: a clear counts for the level and for the partner in the team (clears, kills)')
check(g1 in s['tbUnlockGirl'] and aliendefense.unlocked(Ctx(), aliendefense.GIRL, g1, 1), f'alien: clearing {first} unlocks girl {g1} and reports it')
call('AlienDefense_SaveFightGirl', {'nGirlId': g1})
endless = row['LevelList'][2][0]
call('AlienDefense_LevelSettlement', {'nID': endless, 'nScore': 9000, 'nWave': 26, 'nGirlSkillNum': 2})
call('AlienDefense_LevelSettlement', {'nID': endless, 'nScore': 500, 'nWave': 3})
best = acc.get_attr(aliendefense.GID, aliendefense.S_MAX)
check(acc.get_attr(aliendefense.GID, aliendefense.S_SCORE) == 9500 and best & 0xffff == 9000 and best >> 16 == 26 and acc.get_attr(aliendefense.GID, aliendefense.GIRL_SKILL + g1 - 1) == 2,
      'alien: endless score adds up, best score/wave kept, girl skill uses counted')
check(aliendefense.unlocked(Ctx(), aliendefense.GIRL, g1, 2), 'alien: girl skill 1 unlocked by skill uses')
want = [r for r in gamedata.table('dlc/AlienDefense/alienaward') if r['SeasonID'] == 3 and r['NeedScore'] <= 9500]
_, sa = call('AlienDefense_GetScoreAward', {'nIdx': 0}); _, sb = call('AlienDefense_GetScoreAward', {'nIdx': 0})
check(want and len(sa['tbAward']) >= len(want) and not sb['tbAward'], f'alien: {len(want)} score rewards claimed once')
p = next(i for i, r in pals.items() if r.get('ExtraPassive02Cost') and aliendefense.unlocked(Ctx(), aliendefense.PAL, i, 1))
cash = pals[p]['ExtraPassive02Cost'][0]
acc.set_attr(rewards.CURRENCY_GROUP, cash[0] * 2 + 1, cash[1] + 5)
_, u1 = call('AlienDefense_UpgradeSkill', {'nPalIdx': p, 'nSkillIdx': 1}); _, u2 = call('AlienDefense_UpgradeSkill', {'nPalIdx': p, 'nSkillIdx': 1})
check(u1 == {'nPalIdx': p, 'nSkillIdx': 1} and u2.get('sErr') and acc.get_attr(rewards.CURRENCY_GROUP, cash[0] * 2 + 1) == 5 and acc.get_attr(aliendefense.GID, 301 + p) & 0xf == 1,
      'alien: a bought skill costs its cash once, max level respected')
call('AlienDefense_SetPalFlag', [{'nIdx': free[0], 'nType': 1}, {'nIdx': g1, 'nType': 1, 'bGirl': True}])
check(acc.get_attr(aliendefense.GID, 251 + free[0]) & 3 == 3 and acc.get_attr(aliendefense.GID, 551 + g1) & 3 == 3, 'alien: "seen" flags saved')

# event coins (item LuaType cashbox) are currency: Star Wish coin 4,1,36,1 = cash 61
acc.set_attr(rewards.CURRENCY_GROUP, 123, 0)
rewards.grant(Ctx(), (4, 1, 36, 1), 250)
check(acc.get_attr(rewards.CURRENCY_GROUP, 123) == 250 and not acc.find_stack(4, 1, 36, 1), 'event coins (cashbox items) go to their currency, not the bag')

# Star Wish: story quests in order, skipping costs stamina, decorations drawn with coins, score/page/daily rewards
row = gamedata.table('dlc/starwish/main')[0]
starwish.main = lambda: row
for sid in list(range(1, 100)) + [100 + 3 * q + k for q in range(100, 800) for k in range(3)]: acc.set_attr(starwish.GID, sid, 0)
starwish.on_login(Ctx())
check(acc.get_attr(starwish.GID, 1) == row['ID'], 'star wish: season set at login')
call('StarWish_SetStoryQuestCompleted', {'nID': 102, 'Value': 1})
check(not starwish.done(Ctx(), 102), 'star wish: a quest before its previous one is refused')
c, r = call('StarWish_SetStoryQuestCompleted', {'nID': 101, 'Value': 1, 'bShowPop': True})
call('StarWish_SetStoryQuestCompleted', {'nID': 102, 'Value': 1})
check(starwish.done(Ctx(), 101) and starwish.done(Ctx(), 102) and r['bShowPop'] and acc.get_attr(starwish.GID, 3) == 1, 'star wish: quests 101, 102 done in order, tree stage 1')
rewards.set_vigor(Ctx(), 100); v0 = rewards.vigor(Ctx())
_, r = call('StarWish_AutoCompleteStoryQuest', {'nID': 103})
check(r['bAuto'] and starwish.done(Ctx(), 103) and v0 - rewards.vigor(Ctx()) == row['Presence'], f'star wish: skipping a quest costs {row["Presence"]} stamina')
call('StarWish_AutoCompleteStoryQuest', {'nID': 104})
_, r = call('StarWish_GetStoryQuestAward', {'tbID': [101, 102, 103, 104, 201]})
_, r2 = call('StarWish_GetStoryQuestAward', {'tbID': [101]})
check(r['tbID'] == [101, 102, 103, 104] and r['tbAward'] and not r2['tbID'], 'star wish: quest rewards once, only for done quests')
_, p1 = call('StarWish_GetStoryPageAward', {'nID': 1}); _, p2 = call('StarWish_GetStoryPageAward', {'nID': 1}); _, p3 = call('StarWish_GetStoryPageAward', {'nID': 2})
check(p1['tbAward'] and not p2['tbAward'] and not p3['tbAward'], 'star wish: page 1 reward once, page 2 not done')
call('StarWish_SetSubIDCompleted', {'nID': 201, 'nPos': 3, 'v': 1})
check(acc.get_attr(starwish.GID, 100 + 3 * 201 + 2) == 8, 'star wish: quest step bits saved')
call('StarWish_CleanSubIDCompleted', {'nID': 201})
check(acc.get_attr(starwish.GID, 100 + 3 * 201 + 2) == 0, 'star wish: quest step bits cleared')
cash, cost = row['CashID']
acc.set_attr(rewards.CURRENCY_GROUP, cash * 2 + 1, cost * 3 + 10)
_, l = call('StarWish_LotteryJigsaw', {'nTimes': 5})
check(len(l['tbJigsaw']) == 3 == len(set(l['tbJigsaw'])) and acc.get_attr(rewards.CURRENCY_GROUP, cash * 2 + 1) == 10, 'star wish: 5 draws asked, 3 paid for, 3 different decorations')
for r in gamedata.table('dlc/starwish/jigsaw'): starwish._set_bit(Ctx(), starwish.S_JIGSAW, r['ID'])
acc.set_attr(rewards.CURRENCY_GROUP, cash * 2 + 1, cost)
_, l = call('StarWish_LotteryJigsaw', {'nTimes': 1})
check(l.get('sError') and acc.get_attr(rewards.CURRENCY_GROUP, cash * 2 + 1) == cost, 'star wish: no draw (and no cost) once every decoration is owned')
_, sa = call('StarWish_GetScoreAward', {}); _, sb = call('StarWish_GetScoreAward', {})
n = sum(1 for r in gamedata.table('dlc/starwish/score_award') if r['Score'] <= starwish.score(Ctx()))
check(len(sa['tbAwardList']) >= n > 0 and not sb['tbAwardList'] and acc.get_attr(starwish.GID, 2) == n, f'star wish: {n} collection rewards once')
rep = sorted(starwish.repeat_ids())
star_q = [x for x in quests.active() if x[0] == quests.G_QUEST and x[1] in rep]
check(len(star_q) == len(rep) and all(x[3] == quests.DAILY for x in star_q), 'star wish: repeat tasks are daily quests')
for i in rep: acc.set_attr(quests.G_QUEST, i, 2 * 99)
_, rr = call('StarWish_GetRepeatQuestAward', {'tbTaskID': rep})
check(len(rr['tbID']) == 3, 'star wish: 3 repeat task rewards a day')
_, e1 = call('StarWish_GetRepeatQuestExtraAward', {'nPos': 3}); _, e2 = call('StarWish_GetRepeatQuestExtraAward', {'nPos': 3})
check(e1['tbAward'] and not e2['tbAward'], 'star wish: daily bonus 3 once')
acc.set_attr(starwish.GID, starwish.S_DAY, 1); starwish.on_login(Ctx())
check(acc.get_attr(starwish.GID, starwish.S_EXTRA) == 0, 'star wish: daily bonuses reset on a new day')

# Farm War (season 1): first clear rewards (skill points), records, plants, growth with points, extreme pairs
acc.set_attr(farmwar.GID, 1, 1)
lv1 = 8712
for l in [r['ID'] for r in gamedata.table('farmwar/farmwarout_level')]: acc.set_attr(GID_PASS, l, 0); acc.set_attr(21, l, 0)
for sk in range(10000, 10400): acc.set_attr(farmwar.SKILL_GID, sk, 0)
acc.set_attr(rewards.CURRENCY_GROUP, 109, 0)
_, e = call('FarmWarLogic_EnterLevel', {'nID': lv1})
_, r1 = call('FarmWarLogic_LevelSettlement', {'nID': lv1, 'nSeed': e['nSeed'], 'H': 80, 'W': 12, 'F': [[3, 2], [4, 1]]})
_, r2 = call('FarmWarLogic_LevelSettlement', {'nID': lv1, 'H': 95, 'W': 5})
rec = acc.get_attr(21, lv1)
check(r1['tbAward'] and not r2['tbAward'] and r1['tbNewPlant'] == [10] and acc.get_attr(GID_PASS, lv1) == 2, 'farm war: first clear rewards and new plants once')
check(rec & 0xfff == 95 and rec >> 12 & 0x1ff == 12 and acc.get_attr(farmwar.BUFF_GID, 3) == 2 and acc.get_attr(farmwar.BUFF_GID, 4) == 1, 'farm war: best health and wave kept, buffs seen/bought saved')
pts = acc.get_attr(rewards.CURRENCY_GROUP, 109)
check(pts == 3, f'farm war: skill points from the reward are currency ({pts})')
_, n1 = call('FarmWarLogic_ActiveGrowNode', {'nId': 1, 'nSkillId': 10001})
_, n2 = call('FarmWarLogic_ActiveGrowNode', {'nId': 1, 'nSkillId': 10000})
_, n3 = call('FarmWarLogic_ActiveGrowNode', {'nId': 1, 'nSkillId': 10001})
check(n1.get('sErr') and not n2.get('sErr') and not n3.get('sErr') and farmwar.active(Ctx(), 10001) and acc.get_attr(rewards.CURRENCY_GROUP, 109) == 1, 'farm war: nodes grow in order, each costs a point')
call('FarmWarLogic_ResetGrowNode', {'nId': 1, 'nSkillId': 10000})
check(not farmwar.active(Ctx(), 10000) and not farmwar.active(Ctx(), 10001) and acc.get_attr(rewards.CURRENCY_GROUP, 109) == 3, 'farm war: undoing a node undoes what needs it, points back')
call('FarmWarLogic_UpdateFormation', {'nLevelId': lv1, 'tbTeam': [[20001], [1, 2]]})
check(acc.get_str_attr(farmwar.STR_GID, lv1) == '[[20001],[1,2]]', 'farm war: team saved')
ext = next(r for r in gamedata.table('farmwar/farmwarout_extreme'))
acc.set_attr(farmwar.GID, 1, ext['Schedule']); a_, b_ = ext['SkillID']
for c in [x for x in farmwar._skills(ext['Schedule']).get(a_, {}).get('UnlockCondition') or [] if x[0] == 1]: acc.set_attr(GID_PASS, c[1], 1)
acc.set_attr(rewards.CURRENCY_GROUP, 109, 50)
for c in [x for x in farmwar._skills(ext['Schedule']).get(a_, {}).get('UnlockCondition') or [] if x[0] == 2]: acc.set_attr(farmwar.SKILL_GID, c[1], 1)
for c in [x for x in farmwar._skills(ext['Schedule']).get(b_, {}).get('UnlockCondition') or [] if x[0] == 2]: acc.set_attr(farmwar.SKILL_GID, c[1], 1)
_, x1 = call('FarmWarLogic_ActiveLimitGrowNode', {'nId': ext['ID'], 'nSkillId': a_})
_, x2 = call('FarmWarLogic_ActiveLimitGrowNode', {'nId': ext['ID'], 'nSkillId': b_})
call('FarmWarLogic_SwitchLimitGrowNode', {'nId': ext['ID']})
check(not x1.get('sErr') and x2.get('sErr') and farmwar.active(Ctx(), b_) and not farmwar.active(Ctx(), a_), 'farm war: one skill of an extreme pair, switchable')

# Dream Card: story level first clear (cards, talent points, stars), challenge scores, talents, rewards, run save
for sid in range(0, 1100): acc.set_attr(dreamcard.LEVEL_GID, sid, 0)
for sid in range(1, 700): acc.set_attr(dreamcard.UNLOCK_GID, sid, 0); acc.set_attr(dreamcard.REWARD_GID, sid, 0)
acc.set_attr(rewards.CURRENCY_GROUP, 105, 0)
_, o = call('DreamCard_CheckOpen', {})
check(o['tbID'] and (2 not in o['tbID'] or acc.get_attr(dreamcard.LEVEL_GID, 0) > 0), f'dream card: open modes {o["tbID"]}, challenge period {acc.get_attr(dreamcard.LEVEL_GID, 0)}')
_, e = call('DreamCard_EnterLevel', {'nID': 2, 'nDiff': 1, 'nType': 1})
c, r = call('Chapter_DealLevelSettlement', {'sCmd': 'DreamCard_LevelSettlement', 'tbParam': {'nID': 2, 'nDiff': 1, 'nType': 1, 'nSeed': e['nSeed'], 'nStarValue': 5}})
r = r['tbParam']
rw = next(x for x in gamedata.table('dlc/DreamCard/level_reward') if x['RewardID'] == 2)
check(r.get('nRewardID') == 2 and all(acc.get_attr(dreamcard.UNLOCK_GID, cd) for cd in rw['CardUnlock']) and acc.get_attr(rewards.CURRENCY_GROUP, 105) == rw['MoonNum'][1],
      'dream card: first clear unlocks its cards and gives talent points (through the settlement router)')
_, r2 = call('DreamCard_LevelSettlement', {'nID': 2, 'nDiff': 1, 'nType': 1, 'nStarValue': 2})
check('nRewardID' not in r2 and acc.get_attr(dreamcard.LEVEL_GID, 23) == 7 and acc.get_attr(dreamcard.LEVEL_GID, 21) == 2 and dreamcard.stars(Ctx()) == 3, 'dream card: reward once, stars add up, clears counted')
_, s1 = call('DreamCard_LevelSettlement', {'nID': 21, 'nDiff': 2, 'nType': 2, 'nScore': 150000})
_, s2 = call('DreamCard_LevelFail', {'nID': 21, 'nDiff': 2, 'nType': 2, 'nScore': 90000})
check(s1['NewRecord'] and not s2['NewRecord'] and acc.get_attr(dreamcard.LEVEL_GID, 216) == 150000, 'dream card: challenge best score kept')
acc.set_attr(dreamcard.LEVEL_GID, 0, 1)
_, sr = call('DreamCard_QuickGetScoreReward', {'nId': 1, 'tbIdList': [101, 102]})
check(len(sr['tbAwards']) == 1 and acc.get_attr(dreamcard.REWARD_GID, 101) and not acc.get_attr(dreamcard.REWARD_GID, 102), 'dream card: score reward 101 (100000) yes, 102 (200000) no')
_, st = call('DreamCard_QuickGetStarReward', {'tbIdList': [1, 2]})
check(st['tbAwards'] and acc.get_attr(dreamcard.REWARD_GID, 1) and not acc.get_attr(dreamcard.REWARD_GID, 2), 'dream card: star reward 1 (3 stars) yes, 2 (6) no')
acc.set_attr(rewards.CURRENCY_GROUP, 105, 3)
_, t1 = call('DreamCard_UnlockTalent', {'nID': 502}); _, t2 = call('DreamCard_UnlockTalent', {'nID': 501}); _, t3 = call('DreamCard_UnlockTalent', {'nID': 502})
check(t1.get('sErr') and not t2.get('sErr') and not t3.get('sErr') and acc.get_attr(rewards.CURRENCY_GROUP, 105) == 1, 'dream card: talents in order, paid with points')
call('DreamCard_ResetTalent', {'nID': 501})
check(not acc.get_attr(dreamcard.UNLOCK_GID, 501) and not acc.get_attr(dreamcard.UNLOCK_GID, 502) and acc.get_attr(rewards.CURRENCY_GROUP, 105) == 3, 'dream card: resetting a talent resets those after it, points back')
call('DreamCard_UpdateData', [{'id': 601, 'data': {'nScore': 777, 'Stage': 3}}, {'id': 5, 'data': '{"x":1}'}])
check(acc.get_str_attr(dreamcard.DATA_GID, 601) == '{"nScore":777,"Stage":3}' and acc.get_str_attr(dreamcard.DATA_GID, 5) == '{"x":1}', 'dream card: run saved')
c, en = call('DreamCard_EndlessLevelSettlement', {'nID': 102, 'nType': 3})
check(c.reply_api == 'DreamCard_LevelSettlement' and en['NewRecord'] and acc.get_attr(dreamcard.LEVEL_GID, 1025) == 777, 'dream card: ending a saved endless run records its score')
call('DreamCard_CleanData', {})
check(not acc.get_str_attr(dreamcard.DATA_GID, 601), 'dream card: run save cleared')

# Fishing: a fish picked from the spot, landed with a size for the level, records, exp, meat, rewards, cooking
for sid in list(range(0, 40)) + list(range(10000, 10300)) + list(range(20000, 20400)) + list(range(30000, 30300)): acc.set_attr(fishing.GID, sid, 0)
_, b = call('FishingServer_BeginFishing', {'nNodeID': 11, 'nSelectBait': 0})
fid = b['nfishid']
_, e = call('FishingServer_EndFishing', {'nState': 1})
info = e['tbFishInfo']; f = next(x for x in gamedata.table('dlc/fishing/fish') if x['ID'] == fid)
check(fid in (1, 2) and f['Length'][0][1] <= info['nLength'] <= f['Length'][0][2] and info['nCaughtNum'] == 1 and acc.get_attr(32, 20000 + fid * 10 + 2) == info['nLength'],
      f'fishing: spot 11 gave fish {fid}, {info["nLength"]} long, record kept')
check(acc.get_attr(32, 1) == info['AddExp'][4] > 0 and info['tbDrops'] and acc.get_attr(32, 10111) == 1, 'fishing: exp, fish meat, spot catches')
_, e2 = call('FishingServer_EndFishing', {'nState': 1})
check(e2 == {}, 'fishing: nothing landed without casting first')
call('FishingServer_ReadFishRecord', {'nFishID': fid})
check(not acc.get_attr(32, 20000 + fid * 10 + 5), 'fishing: new-record mark cleared once seen')
_, la = call('FishingServer_GetLevelAward', {'nLevel': 2})
acc.set_attr(32, 1, 100)
_, lb = call('FishingServer_GetLevelAward', {'nLevel': 2}); _, lc = call('FishingServer_GetLevelAward', {'nLevel': 2})
check(la.get('sError') and lb['tbAward'] and lc.get('sError') and fishing.level(Ctx()) == 2, 'fishing: level 2 reward only at level 2, once')
_, ca = call('FishingServer_GetCollectAward', {'nId': 2, 'tbIdList': [1, 2]})
check(ca['tbIdList'] == [1], 'fishing: collection reward 1 (1 point) yes, 2 (2 points) no')
meat = acc.find_stack(5, 25, 1, 1); n0 = int(meat['Count'])
_, cf = call('FishingServer_ConvertFood', {'nFoodID': 2, 'nNum': 1})
check(cf['nFoodID'] == 2 and int(acc.find_stack(5, 25, 1, 1)['Count']) == n0 - 1 and acc.get_attr(32, 30021) > 0, 'fishing: cooking uses fish meat and starts the dish effect')
rewards.grant(Ctx(), (4, 1, 9, 3), 7)
check(acc.get_attr(32, 1) == 107, 'fishing: fishing exp items add fishing exp')

# VirCapture: entering a map, capturing (rolled creature), fights/chests, team, skills, draw, rewards, map state
VC = vircapture
for sid in list(range(0, 200)) + list(range(10000, 19000)): acc.set_attr(VC.GID, sid, 0)
for sid in range(1, 100): acc.set_attr(VC.RIKI_GID, sid, 0)
acc.set_attr(VC.GID, VC.S_ACT, 2); acc.set_attr(VC.GID, VC.S_LEVEL, 1); acc.set_attr(VC.GID, VC.S_DAY, VC._today())
_, e = call('VirCaptureLevel_EnterLevel', {'nLevelID': 5810})
check(e['nSeed'] and acc.get_attr(VC.GID, 10001) == 5810 and acc.get_attr(VC.GID, 10002) == 1 and acc.get_attr(VC.GID, 10011) > 0, 'vircapture: map 5810 set up (round 1, boss picked)')
call('VirCaptureLevel_SavePos', {'nLevelID': 5810, 'nPosX': 100.5, 'nPosY': -20879, 'nPosZ': 234, 'nToward': 90})
check(VC._signed(acc.get_attr(VC.GID, 10004)) == -20879, 'vircapture: position saved (negative too)')
items0 = len(acc.p['Items'])
_, c = call('VirCaptureLevel_SaveCapture', {'nLevelID': 5810, 'nRegionId': 1})
it = acc.item(c['nAddItemId'])
aff = it['Enhance']['Affixs']
check(c['tbGDPL'] == [18, 1, 21, 1] and len(acc.p['Items']) == items0 + 1 and len(aff) == 16 and aff[0] == 1 and 1 <= aff[1] <= 3 and aff[6] > 0 and aff[12] > 0,
      f'vircapture: region 1 gives creature 18-1-21-1 with rolled stats {aff}')
check(acc.get_attr(VC.RIKI_GID, 21) == 1 and acc.get_attr(VC.GID, VC.S_BAG) == 1 and acc.get_attr(VC.GID, VC.COLOR_START + 2) == 1 and VC.point(Ctx(), 5810, 1) == 2,
      'vircapture: collection, storage count, colour count, point done')
check(acc.get_attr(VC.GID, VC.S_EXP) + acc.get_attr(VC.GID, VC.S_LEVEL) > 1, f'vircapture: capture exp (level {acc.get_attr(VC.GID, VC.S_LEVEL)}, exp {acc.get_attr(VC.GID, VC.S_EXP)})')
_, f = call('VirCaptureLevel_SaveFightData', {'nLevelID': 5810, 'nRegionId': 521})
check(any(x[:4] == [4, 3, 1, 1] for x in f['tbRewards']) and VC.point(Ctx(), 5810, 521) == 1, 'vircapture: a magic cube gives its items and is marked done')
call('VirCaptureLevel_ChangeFlag', {'nLevelID': 5810, 'nRegionId': 9})
check(VC.point(Ctx(), 5810, 9) == 1, 'vircapture: a patrol point flagged')
lvl0 = acc.get_attr(VC.GID, VC.S_LEVEL)
rewards.grant(Ctx(), (4, 1, 6, 8), 5000)
check(acc.get_attr(VC.GID, VC.S_LEVEL) > lvl0, f'vircapture: exp items level up ({lvl0} -> {acc.get_attr(VC.GID, VC.S_LEVEL)})')
acc.set_attr(VC.GID, VC.S_LEVEL, 3); acc.set_str_attr(VC.STR_GID, 1, '[]')
_, fm = call('VirCapture_ChangeFormation', {'nId': it['Id']})
check(fm['bAdd'] and acc.get_str_attr(VC.STR_GID, 1) == json.dumps([it['Id']]), 'vircapture: creature added to the team')
call('VirCapture_ChangeFormation', {'nId': 0, 'nUnloadId': it['Id']})
check(acc.get_str_attr(VC.STR_GID, 1) == '[]', 'vircapture: creature taken out of the team')
call('VirCapture_SetLock', {'MonsterId': it['Id'], 'bLock': True})
check(it['Flag'] & 2, 'vircapture: creature locked')
for x in [[5, 25, 2, 2, 50]]: rewards.grant(Ctx(), x[:4], x[4])
_, up = call('VirCapture_UpgradeLevel', {'nId': it['Id'], 'nSkillId': aff[6]})
check(up.get('nLevel') == 2 and it['Enhance']['Affixs'][7] == 2, 'vircapture: creature skill raised to level 2 for its cost')
rewards.grant(Ctx(), (5, 25, 2, 6), 10)
acc.set_attr(VC.GID, VC.S_BAG, 0)
_, gch = call('VirCapture_GachaMonster', {'bTen': True})
check(len(gch['tbAwardList']) == 10 and acc.get_attr(VC.GID, VC.S_BAG) == 10, 'vircapture: 10 creatures drawn')
_, la = call('VirCapture_GetLevelAward', {'nId': 2, 'tbIdList': [1, 2, 49]})
check(la['tbAwardList'] and VC._flag(Ctx(), VC.LEVEL_AWARD, 1) and not VC._flag(Ctx(), VC.LEVEL_AWARD, 49), 'vircapture: level rewards up to the level reached')
_, ra = call('VirCapture_GetRikiAward', {'nId': 2, 'tbIdList': [1]})
check(ra['tbAwardList'] and VC._flag(Ctx(), VC.RIKI_AWARD, 1), f'vircapture: collection reward 1 ({VC.collected(Ctx())} kinds caught)')
call('VirCapture_SwitchDayNight', {'nMapId': 5810})
check(acc.get_attr(VC.GID, 10007) == 2, 'vircapture: day/night switched to night')

# VirCapture tower and trial
for l in range(5820, 5840): acc.set_attr(GID_PASS, l, 0); acc.set_attr(21, l, 0)
for sid in range(141, 161): acc.set_attr(VC.GID, sid, 0)
_, te = call('VirCaptureTower_EnterLevel', {'nID': 5820})
c, ts = call('Chapter_DealLevelSettlement', {'sCmd': 'VirCaptureTower_LevelSettlement', 'tbParam': {'nID': 5820, 'nSeed': te['nSeed'], 'nStar': 7}})
check(ts['tbParam'] and acc.get_attr(GID_PASS, 5820) == 1 and acc.get_attr(21, 5820) & 0xff == 7, 'vircapture tower: first clear drop, 3 stars')
for l in range(5821, 5822): call('VirCaptureTower_LevelSettlement', {'nID': l, 'nStar': 3})
_, sa = call('VirCaptureTower_GetStarAward', {'nChapterId': 1, 'nDifficult': 1, 'nIndex': -1})
_, sb = call('VirCaptureTower_GetStarAward', {'nChapterId': 1, 'nDifficult': 1, 'nIndex': -1})
check(sa['tbAwardList'] and not sb['tbAwardList'] and acc.get_attr(VC.GID, 141) == 2, 'vircapture tower: 5-star chapter reward once')
call('VirCaptureTrial_EnterLevel', {'nID': 5880})
_, tr = call('VirCaptureTrial_LevelSettlement', {'nID': 5880, 'nTotalDamage': 260000})
check(tr['nScore'] == 2500 and acc.get_attr(VC.GID, VC.S_TRIAL_POINTS) >= 2500, 'vircapture trial: score from damage, best kept')

# VirCapture building sim (map 326): tasks, free staff, buildings, staff posts, operating income, upgrades
VB = vircapture_build
for sid in list(range(1000, 1200)) + list(range(10000, 10400)): acc.set_attr(VB.B_GID, sid, 0)
for sid in range(100, 3200): acc.set_attr(VB.STAFF_GID, sid, 0)
for sid in range(100, 1000): acc.set_attr(VB.TASK_GID, sid, 0)
acc.set_attr(rewards.CURRENCY_GROUP, 111, 0)
_, r0 = call('VirCaptureTask_GetReward', {'nId': 101})
check(r0.get('sError'), 'building sim: task 101 needs task 100 first')
call('VirCaptureTask_GetReward', {'nId': 100}); _, r1 = call('VirCaptureTask_GetReward', {'nId': 101}); _, r2 = call('VirCaptureTask_GetReward', {'nId': 101})
check(not r1.get('sError') and r2.get('sError') and acc.get_attr(VB.STAFF_GID, VB._sdata(121, 1)) == 1 and acc.get_attr(VB.TASK_GID, 101) & 1, 'building sim: task 101 rewarded once, staff 121 joins')
t9 = next(r for r in gamedata.table('dlc/vircapture/build/vircapture_task') if r.get('Type') == 9 and not r.get('PreID'))
_, n9 = call('VirCaptureTask_GetReward', {'nId': t9['ID']})
call('VirCaptureTask_DoSomething', {'nType': 9, 'nMapId': 326, 'nCheckTaskId': t9['ID']})
_, y9 = call('VirCaptureTask_GetReward', {'nId': t9['ID']})
check(n9.get('sError') and not y9.get('sError'), f'building sim: a client-counted task ({t9["ID"]}) only after it is reported done')
acc.set_attr(rewards.CURRENCY_GROUP, 111, 5000)
_, u = call('VirCaptureBuild_UpgradeBuild', {'nId': 1})
check(u.get('nLevel') == 1 and acc.get_attr(VB.B_GID, VB._bdata(1, 6)) == 1, 'building sim: building 1 built (free first level)')
_, w = call('VirCaptureBuild_AssignWorker', {'nId': 1, 'nStaffId': 121, 'nStaffState': 1})
check(acc.get_attr(VB.B_GID, VB._bdata(1, 11)) == 121 and acc.get_attr(VB.STAFF_GID, VB._sdata(121, 3)) == 1, 'building sim: staff 121 works in building 1')
rev = VB.building_revenue(Ctx(), VB._building(1)); m0 = VB.money(Ctx(), 326)
_, op = call('VirCaptureBuild_OperateBuilding', {'nMapId': 326})
check(op['nRevenue'] == rev and VB.money(Ctx(), 326) == max(0, m0 + rev) and acc.get_attr(VB.B_GID, 1001) == 1, f'building sim: one operation earns {rev}')
_, ua = call('VirCaptureBuild_UpgradeAttribute', {'nId': 1, 'nAttrIndx': 1})
check(ua.get('nLevel') == 2 and VB.money(Ctx(), 326) == max(0, m0 + rev) - 432, 'building sim: attribute 1 raised for its cost')
call('VirCaptureBuild_AssignWorker', {'nId': 1, 'nStaffId': 121, 'nStaffState': 2})
check(acc.get_attr(VB.B_GID, VB._bdata(1, 11)) == 0 and acc.get_attr(VB.STAFF_GID, VB._sdata(121, 3)) == 0, 'building sim: staff taken out')

for sid in range(0, 10): acc.set_attr(chess.GID, sid, 0)
for sid in range(1, 60): acc.set_attr(chess.MAP_GID, sid, 0); acc.set_attr(chess.END_GID, sid, 0); acc.set_attr(chess.FANS_GID, sid, 0)
chess_row = next(r for r in gamedata.table('challenge/chess/chess') if r['ID'] == 4)
chess.period = lambda: chess_row
_, o = call('RichmanLogic_CheckOpenAct', {})
check(o['bOpen'] and o['nId'] == 4 and acc.get_attr(chess.GID, 0) == 4, 'richman: open as period 4')
_, lo = call('RichManLoveLogic_CheckOpenAct', {})
check(not lo['bOpen'], 'richman love: closed while period 4 runs')
_, e = call('RichmanLogic_EnterMap', {'nId': 4, 'nMapId': 1})
_, e2 = call('RichmanLogic_EnterMap', {'nId': 4, 'nMapId': 1})
check(e['First'] == 1 and e2['First'] == 0 and e['nSeed'], 'richman: first entry flagged once')
fans0 = int((acc.find_stack(*chess.FAN_ITEM) or {}).get('Count', 0))
_, s1 = call('RichmanLogic_MapSettlement', {'mapId': 1, 'nRank': 1})
check(s1['RewardNum'] == 20 and int(acc.find_stack(*chess.FAN_ITEM)['Count']) == fans0 + 20, 'richman: rank 1 pays 20 fan items')
rewards.grant(Ctx(), chess.FAN_ITEM, 200)
_, v = call('RichmanLogic_VoteGirl', {'nId': 1, 'nNum': 200})
_, vr = call('RichmanLogic_ReceiveVoteveReward', {'nId': 1}); _, vr2 = call('RichmanLogic_ReceiveVoteveReward', {'nId': 1})
check(v['nNum'] == 200 and vr['tbAward'] and not vr2['tbAward'], 'richman: 200 votes for girl 1, reward once')
call('RichManLoveLogic_SettlementUnlockEnd', {'nMapId': 1, 'nId': 5}); call('RichManLoveLogic_LikeEnd', {'nId': 5})
check(acc.get_attr(chess.END_GID, 5) == 1 and acc.get_attr(chess.END_GID, 30) == 1, 'richman love: ending unlocked and liked')
acc.set_attr(rewards.CURRENCY_GROUP, 61, 3); call('RichManLoveLogic_UseDice', {})
check(acc.get_attr(rewards.CURRENCY_GROUP, 61) == 2, 'richman love: a die used')

LM = levelmodes
acc.set_attr(LM.ROLE_GID, LM.ROLE_DAY, 0); acc.set_attr(rewards.CURRENCY_GROUP, 15, 0)
for l in (40111, 40112): acc.set_attr(GID_PASS, l, 0); acc.set_attr(21, l, 0)
LM.role_daily(Ctx())
check(acc.get_attr(rewards.CURRENCY_GROUP, 15) == 12, 'role stories: daily memory chips topped up to 12')
_, e = call('Role_EnterLevel', {'nID': 40111})
_, r = call('Chapter_DealLevelSettlement', {'sCmd': 'Role_LevelSettlement', 'tbParam': {'nID': 40111, 'nSeed': e['nSeed'], 'nStar': 0}})
check(r['tbParam'][0] and acc.get_attr(GID_PASS, 40111) == 1, 'role stories: story stage 40111 cleared with its first-clear reward')
_, e2 = call('Role_EnterLevel', {'nID': 40112})
call('Role_LevelFail', {'nID': 40112})
check(acc.get_attr(GID_PASS, 40112) == 0, 'role stories: a failed stage stays uncleared')
paid = next(l for l in gamedata.table('challenge/role/level') if l.get('Consume') and l.get('Num', -1) > 0)
acc.set_attr(GID_PASS, paid['ID'], 1); acc.set_attr(rewards.CURRENCY_GROUP, 15, 12); acc.set_attr(LM.ROLE_GID, LM.ROLE_COUNT + paid['ID'], 0)
_, sw = call('Role_LevelMoppingUp', {'nID': paid['ID'], 'nMultiple': 1})
check(sw['tbAward'] and acc.get_attr(rewards.CURRENCY_GROUP, 15) == 12 - paid['Consume'] and acc.get_attr(LM.ROLE_GID, LM.ROLE_COUNT + paid['ID']) == 1, f'role stories: sweeping {paid["ID"]} costs {paid["Consume"]} chips and counts')
acc.set_attr(LM.ROLE_GID, LM.ROLE_DAY, 0)
LM.role_daily(Ctx())
check(acc.get_attr(LM.ROLE_GID, LM.ROLE_COUNT + paid['ID']) == 0, 'role stories: run counts reset on a new day')
for l in (6001,): acc.set_attr(GID_PASS, l, 0)
_, te = call('TowerEventChapter_EnterLevel', {'nID': 6001})
_, ts = call('TowerEventChapter_LevelSettlement', {'nID': 6001, 'nStar': 1})
check(ts[0] and acc.get_attr(GID_PASS, 6001) == 1, 'tower event: stage 6001 first clear')
fl = gamedata.table('fun_timed/level')[0]; acc.set_attr(21, fl['ID'], 0)
call('FunTimed_EnterLevel', {'nID': fl['ID']})
_, fs = call('FunTimed_LevelSettlement', {'nID': fl['ID'], 'nScore': fl['StarCondition'][1][1]})
_, fs2 = call('FunTimed_LevelSettlement', {'nID': fl['ID'], 'nScore': fl['StarCondition'][1][1]})
check(len(fs[0]) >= 2 and not fs2[0] and acc.get_attr(21, fl['ID']) & 7 == 3, 'fun timed: two star rewards for the score, once')
CT = climbtowerlogic
_, cc = call('ClimbTowerLogic_CheckCycleLevel', {})
check(cc['timeID'] == acc.get_attr(CT.GID, 1) and cc['cfg']['nEndTime'] > 0, f'challenge tower: period {cc["timeID"]}')
first = CT.layers(Ctx())[0][2][0]
lvl = int(CT._order(first).get('LevelID') or first); acc.set_attr(GID_PASS, lvl, 0); acc.set_attr(CT.GID, CT.LEVEL + first, 0); acc.set_attr(CT.GID, CT.LAYER + 1, 0)
call('ClimbTowerLogic_RecordProgres', {'nID': first, 'nArea': 2, 'nStar': 7, 'tbRoleHP': [[1, 500]], 'nTeamEnergy': 30})
check(acc.get_attr(CT.GID, CT.S_PROG1) == first | 2 << 24 and acc.get_attr(CT.GID, 11) == 500 and CT.level_stars(Ctx(), first) == 3, 'challenge tower: progress, HP and area stars saved')
call('TowerLevel_EnterLevel', {'nID': lvl})
call('TowerLevel_LevelSettlement', {'nID': lvl, 'nTowerID': first, 'nStar': 7})
check(acc.get_attr(CT.GID, CT.S_PROG1) == 0 and CT.level_stars(Ctx(), first) >= 3 and acc.get_attr(CT.GID, CT.LEVEL + first) >> 12 & 1 and acc.get_attr(GID_PASS, lvl) == 1, 'challenge tower: clear records area stars and resets progress')
_, gr = call('ClimbTowerLogic_GetReward', {'nType': 1, 'nLayer': 1})
_, gr2 = call('ClimbTowerLogic_GetReward', {'nType': 1, 'nLayer': 1})
check(gr['tbRewards'] and not gr2['tbRewards'] and acc.get_attr(CT.GID, CT.LAYER + 1) & 0xf, 'challenge tower: layer 1 rewards once')

ssr = next(r for r in gamedata.table('activity/activities') if r.get('Class') == 'diy_ssr')
acc.set_attr(50, ssr['Id'] * 10 + 3, 0)
c, rs = call('Activity_GetAward', {'nId': ssr['Id'], 'nIndex': 2})
_, rs2 = call('Activity_GetAward', {'nId': ssr['Id'], 'nIndex': 3})
pick = ssr['CustomData'][1][1]
check(c.reply_api == 'Activity_UpdateActiveWidget' and rs['tbRewards'] and rs['tbRewards'][0][:4] == pick[:4] and not rs2['tbRewards'], f'beginner SSR choice gives {pick[:4]} once')
aq = next(r for r in gamedata.table('activity/activities') if r.get('Class') == 'activity_quest' and r.get('Normal'))
qid = aq['Normal'][0]
acc.set_attr(7, qid, 2 * 9999)
_, qr = call('Activity_GetAward', {'nId': aq['Id'], 'nQuestId': qid})
check(qr['tbRewards'] and acc.get_attr(7, qid) & 1, f'activity quest {qid} claimed')
acc.set_attr(105, 0, 0); acc.set_attr(105, 1, 0)
import datetime
extras.clock.now = lambda: int(datetime.datetime.now().replace(hour=12, minute=0).timestamp())
v0 = rewards.vigor(Ctx())
_, sp = call('VigourSupply_ReceiveVigour', {'nId': 1}); _, sp2 = call('VigourSupply_ReceiveVigour', {'nId': 1}); _, sp3 = call('VigourSupply_ReceiveVigour', {'nId': 2})
check(sp == [4, 30] and sp2 == [] and sp3 == [] and rewards.vigor(Ctx()) - v0 == 30, 'lunch stamina +30 once at noon, supper not yet')
for l in range(6001, 6011): acc.set_attr(GID_PASS, l, 1)
acc.set_attr(13, 1, 0)
_, tr = call('TowerEventLogic_GetReward', {'nChapterID': 1})
check(tr['tbRewards'] and acc.get_attr(13, 1), 'tower event chapter 1 rewards')

wb_row = gamedata.table('challenge/worldboss/worldbosslist')[0]
worldboss.period = lambda: wb_row
for sid in range(0, 1100): acc.set_attr(worldboss.GID, sid, 0)
_, wo = call('WorldBossLogic_CheckOpen', {})
check(wo['nOpen'] == 1 and acc.get_attr(179, 2) == 3, 'world boss open, 3 attempts')
for dmg in (40000000, 90000000):
    _, we = call('WorldBossLogic_EnterLevel', {'nID': 1, 'nActID': 1, 'nLevelID': 2501})
    call('Chapter_DealLevelSettlement', {'sCmd': 'WorldBossLogic_LevelSettlement', 'tbParam': {'nID': 1, 'nActID': 1, 'nLevelID': 2501, 'nDamageNum': dmg}})
dm, _ = worldboss.runs(Ctx(), 1)
check(dm == [40000000, 90000000] and acc.get_attr(179, 2) == 1, 'world boss runs recorded, attempts used')
check(quests.get(acc, 7, 21009)[0] == 130000000 and quests.get(acc, 7, 21014)[0] == 2, 'world boss damage and run tasks progressed')
_, wr = call('WorldBossLogic_GetReward', {'tbTaskID': [21009]})
check(wr['tbAward'], 'world boss damage task reward')

for sid in range(0, 400): acc.set_attr(rmol.GID, sid, 0)
for l in (10001, 20001): acc.set_attr(rmol.LEVEL_GID, l, 0)
call('DLC_RMOL_EnterLevel', {'Session': 1, 'Level': 10001})
_, e1 = call('DLC_RMOL_LevelEnd', {'Level': 10001, 'IsVictory': True, 'Stars': []})
_, e2 = call('DLC_RMOL_LevelEnd', {'Level': 10001, 'IsVictory': True, 'Stars': []})
check(e1['ExpGain'] == 400 and e2['ExpGain'] == 0 and acc.get_attr(rmol.LEVEL_GID, 10001) >> 31 and acc.get_attr(rmol.GID, 100) == 400, 'rmol: first story win gives 400 grow exp once')
_, c1 = call('DLC_RMOL_LevelEnd', {'Level': 20001, 'IsVictory': True, 'Stars': [True, False, True]})
check(acc.get_attr(rmol.LEVEL_GID, 20001) & 0b1010 == 0b1010, 'rmol: challenge stars recorded')
acc.set_attr(rmol.GID, 100, 2500)
_, ga = call('DLC_RMOL_Get_Grow_Level_Awards', {'Session': 1, 'Levels': [2, 3, 9]})
check(ga['Levels'] == [2, 3] and ga['Awards'], 'rmol: grow rewards up to level 3')

dq = next(r for r in gamedata.table('achievement/quest_s') if r.get('Rewards'))
for r in gamedata.table('achievement/quest_s'):
    for k in (1, 2, 3): acc.set_attr(156, 3 * r['ID'] + k, 0)
for p in dq.get('PreID') or []:
    acc.set_attr(156, 3 * p + 1, 99)
got = None
for _ in range(int(dq.get('CheckValue') or 1)):
    _, got = call('DecryptLogic_SetCompleted', {'nID': dq['ID'], 'Value': 1})
_, again = call('DecryptLogic_SetCompleted', {'nID': dq['ID'], 'Value': 1})
check(got.get('tbRewards') and not again.get('tbRewards'), f'riddle {dq["ID"]} solved, reward once')

R3 = rogue3d
for sid in list(range(0, 800)) + [1001, 1004, 1006, 1007, 1008]: acc.set_attr(R3.GID, sid, 0)
_, ro = call('Rogue3D_CheckOpenAct', {})
call('Rogue3D_SelectDiff', {'nDiffId': 1}); call('Rogue3D_SelectTalent', {'nTalentId': 3})
check(ro['bOpen'] and acc.get_attr(R3.GID, 5) == 1 and acc.get_attr(R3.GID, 6) in (100, 101) and acc.get_attr(R3.GID, 7) == 3, 'rogue3d: open, difficulty and talent chosen')
call('Rogue3D_EnterLevel', {'nDiffId': 1})
call('Rogue3D_SaveFightData', {'tbData': {'nodeId': 4, 'tbMission': [3]}})
check(json.loads(acc.get_str_attr(R3.STR_GID, 1))['nodeId'] == 4, 'rogue3d: run saved for resuming')
_, rs = call('Rogue3D_LevelSettlement', {'nDiffId': 1, 'tbFightData': {'nodeId': 6}})
check(rs['tbAward'] and acc.get_attr(R3.GID, 2) + acc.get_attr(R3.GID, 3) > 1 and acc.get_attr(R3.GID, 21) == 1 and acc.get_str_attr(R3.STR_GID, 1) == '', f'rogue3d: run finished, exp/tech points {rs["tbAward"]}, clear counted, save cleared')
acc.set_attr(1, 51, 500)
_, ut = call('Rogue3D_UpgradeTech', {'nTechId': 101})
check(ut == {} and acc.get_attr(R3.GID, 101) == 1 and acc.get_attr(1, 51) == 420, 'rogue3d: tech 101 upgraded for 80 points')
acc.set_attr(R3.GID, 3, 3)
_, la = call('Rogue3D_GetLevelAward', {'tbIdList': [2, 3, 4]})
check(len(la['tbAward']) == 2, 'rogue3d: level rewards 2 and 3')

BR = bagrogue
for sid in range(0, 600): acc.set_attr(BR.GID, sid, 0)
for sid in (1, 2, 3, 5, 10): acc.set_str_attr(BR.STR, sid, '')
_, bo = call('BagRogue_CheckOpenAct', {})
check(not bo['bOpen'] or acc.get_attr(BR.GID, 1) == bo['nId'], f'bagrogue: open check {bo}')
if not bo['bOpen']: acc.set_attr(BR.GID, 1, BR._t('timelist')[-1]['Id'])
_, fe = call('BagRogue_FirstEnter', {})
check(fe['bSet'] and acc.get_attr(BR.GID, 8) == 1, 'bagrogue: first enter')
_, nm = call('BagRogue_CheckNewMapNode', {})
cf = BR.conf(Ctx())
mid = acc.get_attr(BR.GID, 4)
check(mid in cf['MapID'] and acc.get_attr(BR.GID, 3) == cf['BagVolume'] and acc.get_attr(1, cf['InitialCoin'][0] * 2 + 1) == cf['InitialCoin'][1], f'bagrogue: run started on map {mid} with {cf["BagVolume"]} grids and starting coins')
first = next(r for r in BR.map_nodes(mid) if not r.get('PreNode'))
later = next(r for r in BR.map_nodes(mid) if r['Line'] == 3)
_, bad = call('BagRogue_NodeWalk', {'nNodeId': later['NodeId']})
check(bad.get('sErr') and acc.get_attr(BR.GID, 6) == 0, 'bagrogue: cannot jump ahead on the map')
_, wk = call('BagRogue_NodeWalk', {'nNodeId': first['NodeId']})
nd = BR.nodes(Ctx())[f'N{first["NodeId"]}']
check(acc.get_attr(BR.GID, 6) == first['NodeId'] and nd['T'] == 1 and nd['D'][0], f'bagrogue: first node is a fight on level {nd["D"][0]}')
call('BagRogue_EnterLevel', {'nID': nd['D'][0]})
_, st = call('BagRogue_LevelSettlement', {'nID': nd['D'][0], 'nStar': 1})
nd = BR.nodes(Ctx())[f'N{first["NodeId"]}']
check(st['tbAward'] and nd.get('P') == 1 and (len(nd['D']) > 1 and nd['D'][1] or len(nd['D']) > 2 and nd['D'][2]), f'bagrogue: fight won, coins {st["tbAward"]}, choices {nd["D"][1:]}')
old = list(nd['D'])
acc.set_attr(BR.GID, 13, 1)
call('BagRogue_AwardRefresh', {})
check(acc.get_attr(BR.GID, 13) == 0, 'bagrogue: award re-roll used')
_, sa = call('BagRogue_LevelSelectAward', {'nSelectIdx': 1})
nd = BR.nodes(Ctx())[f'N{first["NodeId"]}']
check(nd['C'] == 1 and (BR.items(Ctx()) or BR.relics(Ctx())), f'bagrogue: award taken, bag {BR.items(Ctx())} relics {BR.relics(Ctx())}')
its = BR.items(Ctx())
if its:
    u = its[0][0]
    check(acc.get_attr(BR.GID, 7) == 1, 'bagrogue: new item waits off the grid')
    call('BagRogue_EquipBag', {'tbList': [[u, False, 10, 0]]})
    check(json.loads(acc.get_str_attr(BR.STR, 2)) == {f'A{u}': [10, 0]} and acc.get_attr(BR.GID, 7) == 0, 'bagrogue: item placed on the bag grid')
    tp = its[0][1]
    u2 = BR.add_item(Ctx(), tp)
    _, up = call('BagRogue_UpgradeItem', {'nUniqueA': u, 'nUniqueB': u2})
    nx = BR._next_quality(tp)
    check(up.get('nUniqueA') == u and BR._unpack(Ctx(), BR.BAG, u)[0] == nx and not BR._unpack(Ctx(), BR.BAG, u2), f'bagrogue: two {tp} merged into {nx}')
    coins = acc.get_attr(1, 83)
    _, sl = call('BagRogue_SellItem', {'nUniqueId': u})
    check(sl == {'nUniqueId': u} and acc.get_attr(1, 83) > coins and not BR.items(Ctx()), 'bagrogue: item sold for coins')
nxt = [r for r in BR.map_nodes(mid) if first['NodeId'] in (r.get('PreNode') or [])]
adv = next((r for r in nxt if r['EventType'] == 2), None)
if adv:
    call('BagRogue_NodeWalk', {'nNodeId': adv['NodeId']})
    nd = BR.nodes(Ctx())[f'N{adv["NodeId"]}']
    _, sv = call('BagRogue_SelectAdventure', {'nSelectIdx': 1})
    check(nd['T'] == 2 and nd['D'] and BR.nodes(Ctx())[f'N{adv["NodeId"]}']['C'] == 1, f'bagrogue: adventure {nd["D"]} chosen')
sh = next(r for r in BR.map_nodes(mid) if r['EventType'] == 3)
acc.set_attr(BR.GID, 6, 0)
acc.set_str_attr(BR.STR, 1, json.dumps({f'N{p}': {'T': 1, 'D': [0], 'C': 1} for p in sh['PreNode']}))
acc.set_attr(BR.GID, 6, sh['PreNode'][0])
_, sw = call('BagRogue_NodeWalk', {'nNodeId': sh['NodeId']})
nd = BR.nodes(Ctx())[f'N{sh["NodeId"]}']
check(nd['T'] == 3 and len(nd['D']) == 3 and nd['C'] == 1, f'bagrogue: shop with {nd["D"]}')
acc.set_attr(1, 83, 5000)
_, by = call('BagRogue_StoreBuyItem', {'nSelectIdx': 2})
nd = BR.nodes(Ctx())[f'N{sh["NodeId"]}']
check(by.get('nUniqueId') and nd['S'] == 4 and acc.get_attr(1, 83) == 5000 - BR.jigsaw(nd['D'][1])['Price'], 'bagrogue: shop item bought, sold-out bit set')
_, again = call('BagRogue_StoreBuyItem', {'nSelectIdx': 2})
check(again.get('sErr'), 'bagrogue: a sold item cannot be bought twice')
call('BagRogue_RefreshStore', {})
nd = BR.nodes(Ctx())[f'N{sh["NodeId"]}']
check(nd['R'] == 1 and nd['S'] == 0, 'bagrogue: shop re-rolled')
st_cfg = next(r for r in BR._t('store') if r['Id'] == sh['StoreId'])
if st_cfg.get('OpenCrafting'):
    a1, a2 = BR.add_item(Ctx(), 1011), BR.add_item(Ctx(), 1021)
    _, cr = call('BagRogue_DoCraftItem', {'nUniqueIdA': a1, 'nUniqueIdB': a2})
    nd = BR.nodes(Ctx())[f'N{sh["NodeId"]}']
    check(len(nd.get('CD') or []) == 3 and all(BR.jigsaw(t)['Quality'] == 2 for t in nd['CD']), f'bagrogue: two quality-1 items crafted into quality-2 choices {nd.get("CD")}')
    _, sc = call('BagRogue_SelectCraftItem', {'nIndex': 1})
    check(sc.get('nUniqueId') and 'CD' not in BR.nodes(Ctx())[f'N{sh["NodeId"]}'], 'bagrogue: crafted item taken')
it = BR.items(Ctx())[0]
_, rf = call('BagRogue_ReforgeItem', {'nUniqueId': it[0], 'tbAffixIdx': [1]})
check(rf == {} and acc.get_attr(BR.GID, 18) == 1, f'bagrogue: affixes of {it[1]} reforged')
end_map = next(m for m in sorted({r['Id'] for r in BR._t('mapnode')}) if any(r['EventType'] == 6 for r in BR.map_nodes(m)))
en = next(r for r in BR.map_nodes(end_map) if r['EventType'] == 6)
acc.set_attr(BR.GID, 4, end_map)
acc.set_str_attr(BR.STR, 10, '[1, 2]')
acc.set_str_attr(BR.STR, 1, json.dumps({f'N{p}': {'T': 5, 'D': [2], 'C': 1} for p in en['PreNode']}))
acc.set_attr(BR.GID, 6, en['PreNode'][0])
call('BagRogue_NodeWalk', {'nNodeId': en['NodeId']})
nd = BR.nodes(Ctx())[f'N{en["NodeId"]}']
check(nd['T'] == 6 and nd['D'][0] == 2 and nd['D'][1], f'bagrogue: ending node, story {nd["D"][0]}, colosseum level {nd["D"][1]}')
_, ss = call('BagRogue_SaveItemToExternStorage', {'nUniqueId': it[0], 'nNodeId': en['NodeId']})
check(ss.get('tbExternItem') and BR.stored(Ctx()) and acc.get_attr(BR.GID, 19) == it[1], 'bagrogue: item kept in storage for later runs')
call('BagRogue_LevelSettlement', {'nID': nd['D'][1], 'nScore': 12345, 'nTime': 200, 'tbRoleFormation': [[103153, True]]})
rec = json.loads(acc.get_str_attr(BR.STR, 5))
check(rec['TotalBestScore'] == 12345 and rec['CurScore'] == 12345, 'bagrogue: colosseum score recorded')
c42 = acc.get_attr(1, 85)
_, fin = call('BagRogue_NodeFinish', {})
check(fin['tbAward'] and acc.get_attr(1, 85) > c42 and acc.get_attr(BR.GID, 4) == 0 and not BR.items(Ctx()) and acc.get_attr(BR.GID, 2) >> 16 == 1 and acc.get_attr(BR.GID, 15) >> 2 & 1, f'bagrogue: run finished, rewards {fin["tbAward"]}, ending 2 unlocked, success counted')
su = BR.stored(Ctx())[0][0]
call('BagRogue_SelectExternStorageItem', {'tbUniqueId': [su]})
call('BagRogue_CheckNewMapNode', {})
check(len(BR.items(Ctx())) == 1 and not BR.stored(Ctx()) and acc.get_attr(BR.GID, 19) == 0, 'bagrogue: the kept item starts the next run')

BP = bosspvp
for k in [k for k in list(acc.p.get('StrAttrs', {})) if int(k) >> 16 == BP.GID]: del acc.p['StrAttrs'][k]
_, op = call('BossPvpLogic_GetOpenID', {})
row = gamedata.by_id('challenge/bosspvp/boss_challenge').get(op.get('nID'))
check(row and acc.get_str_attr(BP.GID, 1) == str(BP._daily_num()), f'boss pvp: period {op.get("nID")}, {acc.get_str_attr(BP.GID, 1)} attempts today')
b1 = BP.boss_ids(row)[0]
team = next((x for x in acc.p.get('Solutions') or [] if x.get('Member1')), {})
_, en = call('BossPvpLogic_EnterLevel', {'nID': b1, 'nDifficulty': 1, 'nTeamID': team.get('Index', 1), 'tbEntrie': []})
_, st = call('BossPvpLogic_LevelSettlement', {'nID': b1, 'nDiff': 1, 'nTime': 95, 'ResidueTime': 0})
base = BP.SUB * b1 + BP.BASE
rec = json.loads(acc.get_str_attr(BP.GID, base + 1) or '{}')
check(en.get('nSeed') and st['nScore'] == BP.score(b1, 1, 0) > 0 and BP._get(Ctx(), base + 4) == st['nScore'] and BP._get(Ctx(), base + 8) == 1, f'boss pvp: difficulty 1 cleared for {st["nScore"]} points')
check(rec.get('role') == team.get('Member1') and BP._get(Ctx(), 1) == BP._daily_num() - 1, f'boss pvp: team recorded ({rec.get("role")}), one attempt used')
_, ga = call('BossPvpLogic_GetReward', {'tbTaskID': row['tbTaskID']})
check(len(ga['tbAward']) >= 1, f'boss pvp: difficulty-1 task reward {ga["tbAward"]}')
call('BossPvpLogic_EnterLevel', {'nID': b1, 'nDifficulty': 2, 'nTeamID': 1})
call('BossPvpLogic_LevelFail', {'nID': b1, 'nDiff': 2, 'tbLog': {'5': 3}})
check(BP._get(Ctx(), base + 7) == 2 and BP._get(Ctx(), 1) == BP._daily_num() - 2, 'boss pvp: a lost fight counts as a try and uses an attempt')
top = BP._max_diff(b1)
call('BossPvpLogic_EnterLevel', {'nID': b1, 'nDifficulty': top, 'nTeamID': 1})
_, s5 = call('BossPvpLogic_LevelSettlement', {'nID': b1, 'nDiff': top, 'nTime': 60, 'ResidueTime': 120})
check(s5['nScore'] == BP.score(b1, top, 120) and BP._get(Ctx(), 1) == BP._daily_num() - 2, f'boss pvp: top difficulty {top} scores {s5["nScore"]} with time bonus and costs no attempt')
call('BossPvpLogic_EnterLevel', {'nID': b1, 'nDifficulty': 1, 'nTeamID': 1})
call('BossPvpLogic_LevelSettlement', {'nID': b1, 'nDiff': 1, 'nTime': 50, 'ResidueTime': 0})
check(BP._get(Ctx(), base + 4) == s5['nScore'], 'boss pvp: a lower score keeps the best record')
call('BossPvpLogic_Record', {'nID': b1, 'bRecord': True})
check(BP._get(Ctx(), base + 4) == BP.score(b1, 1, 0), 'boss pvp: the player can replace the record with the new team')
acc.set_str_attr(BP.GID, BP.POS + 2, '4')
b2 = BP.boss_ids(row)[1]
call('BossPvpLogic_LevelMopup', {'nID': b2, 'nDiff': 1})
check(BP._get(Ctx(), BP.SUB * b2 + BP.BASE + 8) == min(4, BP._max_diff(b2) - 1), 'boss pvp: skip clears up to the best difficulty reached before')

DZ = darkzone
acc.set_attr(DZ.GID, DZ.S_ACT, 3)
call('DarkZone_EnterLevel', {'nLevelID': 5461})
call('DarkZone_SaveFightData', {'nLevelID': 5461, 'tbData': [5461, [3], [], [], {'pos': [1, 2, 3]}]})
check(acc.get_attr(DZ.GID, 2) & 0xffff == 5461 and json.loads(acc.get_str_attr(DZ.GID, 2))[0] == 5461, 'dark zone: entered, exploration saved')
call('DarkZone_EndExplore', {'nLevelID': 5461})
check(acc.get_str_attr(DZ.GID, 2) == '', 'dark zone: ending the exploration clears the save')

RK = riki
rows = gamedata.table('riki/Riki')
skin = next(r for r in rows if r.get('Type') == 5 and r.get('Condition'))
RK.set_bit(acc, skin['Id'], False)
acc.add_item(*skin['Condition'][:4])
check(RK.has(acc, skin['Id']) and (GID_RK := RK.place(skin['Id'])) and acc.get_attr(103, GID_RK[0] + 500) >> GID_RK[1] & 1, f'archive: outfit entry {skin["Id"]} unlocked with a red dot when the outfit is created')
c = Ctx(); RK.flush(c)
check(c.sync.custom and not acc.attr_changes, 'archive: unlocks are sent to the client')
mon = next(r for r in rows if r.get('Type') == 4)
RK.set_bit(acc, mon['Id'], False); RK.on_monsters(acc, [mon['Condition'][0]])
fr = next(r for r in rows if r.get('Type') == 7)
RK.set_bit(acc, fr['Id'], False); call('RikiLogic_AddExploreRiki', fr['Condition'][1])
check(RK.has(acc, mon['Id']) and RK.has(acc, fr['Id']), 'archive: monster and story-fragment entries unlocked')
cg = next(r for r in rows if r.get('Type') == 10)
call('RikiLogic_SetCGRikiLoading', {'tbID1': [cg['Id']], 'tbID2': []}); on = RK.has(acc, cg['Id'])
call('RikiLogic_SetCGRikiLoading', {'tbID1': [], 'tbID2': [cg['Id']]})
check(on and not RK.has(acc, cg['Id']), 'archive: CG chosen and removed as loading picture')
check(RK.place(1143) == (5, 23) and RK.place(5109) == (124, 19) and RK.place(3001) == (61, 1),
      'archive: entry places match the client (riki.lua GetTask: bit = (id % 1000) % 30)')
role = next(r for r in rows if r.get('Type') == 1 and r.get('Condition'))
new = Account(os.path.join(os.path.dirname(tmp), 'new.json'), {'Data': {'Pid': 800000099, 'Items': [], 'Attrs': {}}})
osid = RK.place(role['Id'])[0]
new.set_attr(103, osid, 1 << (role['Id'] % 30)); new.set_attr(103, osid + 500, 1 << (role['Id'] % 30))
moved = RK.repair(new)
check(moved and RK.has(new, role['Id']) and new.get_attr(103, osid) == 1 << RK.place(role['Id'])[1] and RK.repair(new) == 0,
      f'archive: a bit the old server put at the wrong place is moved once (entry {role["Id"]})')

PF = profile
card = next(it for it in acc.p['Items'] if (it['Template'] & 0xffff) == 1)
c, r = call('PlayerSetting_ChangeAccountShowCard', {'nItemID': card['Id'], 'nIndex': 4})
check(r is None and acc.p['ShowItems'][6] == card['Id'] and c.sync.show_items, 'profile: 4th showcase character set and synced')
_, bad = call('PlayerSetting_ChangeAccountShowCard', {'nItemID': 99999999, 'nIndex': 1})
check(bad == '"tip.BadParam"', 'profile: an item the player does not own is refused')
call('PlayerSetting_SetBirthday', {'nMouth': 7, 'nDay': 23}); call('PlayerSetting_SetBitthdayShow', {'bShow': False})
check(acc.p['ShowAttrs'][21:24] == [7, 23, 2], 'profile: birthday set and shown')

SP = supportpity
acc.set_attr(102, 6, 0)
_, ss = call('Daily_SetSelectSuit', {'Suit': 14, 'Type': 6})
acc.set_attr(1, 9, 5000)
for _ in range(2):
    call('Daily_EnterLevel', {'nLevelID': 251, 'nMultiple': 1})
    call('Chapter_DealLevelSettlement', {'sCmd': 'Daily_LevelSettlement', 'tbParam': {'nID': 251}})
check(ss == {'SuitId': 14} and acc.get_attr(102, 6) == 14 << 16 | 2, f'logistics pity: set 14 chosen, 2 runs counted ({acc.get_attr(102, 6) & 0xffff})')
_, early = call('Daily_GetGuaranteeReward', {'Suit': 14, 'Type': 6})
acc.set_attr(102, 6, 14 << 16 | 101)
_, gr = call('Daily_GetGuaranteeReward', {'Suit': 14, 'Type': 6})
check(early is None and gr['tbItem'][0][2] == 14 and acc.get_attr(102, 6) == 14 << 16 | 1, f'logistics pity: claimable at 100 runs only, gave {gr["tbItem"]}')

EM = extramission
acc.set_attr(60, 170, 0)
_, eo = call('Extra_Mission_OpenTask', {'nActivityId': 170, 'nTaskIdx': 1})
row = activities.activity(170)
quests._put(Ctx(), quests.G_QUEST, row['CustomData1'][0], 1, False)
c, ea = call('Extra_Mission_GetTaskAward', {'nActivityId': 170, 'nTaskIdx': 1})
_, eb = call('Extra_Mission_GetTaskAward', {'nActivityId': 170, 'nTaskIdx': 1})
check(eo.get('sAPI') == 'Extra_Mission_OpenTask' and acc.get_attr(50, 170 * 10 + 3) == row['CustomData1'][0] and acc.get_attr(60, 170) & 1, 'extra missions: task 1 opened')
check(c.reply_api == 'Activity_UpdateActiveWidget' and ea['tbAwards'] and not eb['tbAwards'], f'extra missions: task reward once {ea["tbAwards"]}')
_, es = call('Extra_Mission_GetSumAward', {'nActivityId': 170})
check(not es['tbAwards'], 'extra missions: final reward needs all seven')

RS = rogue3d_score
for sid in list(range(2401, 2461)): acc.set_attr(124, sid, 0)
pt = next(p for p in gamedata.table('dlc/rogue3d/infinityPoint') if p.get('TypeID') == 2)
call('Rogue3DScoreModel_EnterScoreLevel', {'nBattleId': 1, 'nID': 8476})
_, sc = call('Rogue3DScoreModel_ScoreLevelSettlement', {'nBattleId': 1, 'nID': 8476, 'tbMonsterList': [[pt['ID'], 200]], 'tbLastBoss': [pt['ID'], 5000]})
check(sc['nNewScore'] > 0 and acc.get_attr(124, 2401) == sc['nNewScore'], f'rogue3d score: battle 1 scored {sc["nNewScore"]}')
acc.set_attr(124, 2401, 99999)
_, aw = call('Rogue3DScoreModel_LevelScoreAward', {'nLevelId': 1, 'tbIdList': [1, 2]})
_, aw2 = call('Rogue3DScoreModel_LevelScoreAward', {'nLevelId': 1, 'tbIdList': [1, 2]})
check(aw['tbIdList'] == [1, 2] and aw['tbAward'] and not aw2['tbIdList'], 'rogue3d score: score rewards once')
_, bb = call('Rogue3DScoreModel_BuffLevelSettlement', {'nBattleId': 1, 'nWaves': 9, 'tbSaveBuff': [2]})
check(bb['tbAward'] and RS.buff_unlocked(Ctx(), 2), f'rogue3d score: buff battle rewards and buff 2 unlocked ({len(bb["tbAward"])} rewards)')
call('Rogue3DScoreModel_SaveBuffPlan', {'nIndex': 2, 'tbPlayerBuff': ['1-2-3-4', 5], 'tbCommonBuff': [2]})
check(json.loads(acc.get_str_attr(56, 8))['tbCommonBuff'] == [2], 'rogue3d score: buff plan 2 saved')

RJ = rogue3d_journey
for sid in list(range(2001, 2320)): acc.set_attr(124, sid, 0)
_, v0 = call('Rogue3D_VisitJourneyNode', {'nNodeID': 100, 'nPeriodID': 2})
ln = next(l for l in gamedata.table('dlc/rogue3d/journey_line') if l['PeriodsID'] == 2 and l['ID'] == 1)
for c in ln.get('UnlockCondition') or []: acc.set_attr(1, c[0] * 2 + 1, 5)
_, ul = call('Rogue3D_UnlockJourneyLine', {'nLineID': 1, 'nPeriodID': 2})
nxt = next(r for r in gamedata.table('dlc/rogue3d/journey_map') if r['PeriodsID'] == 2 and 1 in r['Line'] and r['ID'] != 100)
_, v1 = call('Rogue3D_VisitJourneyNode', {'nNodeID': nxt['ID'], 'nPeriodID': 2})
_, again = call('Rogue3D_VisitJourneyNode', {'nNodeID': nxt['ID'], 'nPeriodID': 2})
check(v0.get('nNodeID') == 100 and ul.get('nLineID') == 1 and RJ._nib(Ctx(), RJ.LINE, 1) == 1, 'journey: start visited, path 1 opened with keys')
check(v1.get('nNodeID') == nxt['ID'] and again.get('sErr'), f'journey: next node visited once ({v1})')
acc.set_attr(1, 40 * 2 + 1, 1); call('Rouge3D_ExchangeJourneyKey', {'nNodeID': 38, 'nTargetCashID': 33})
check(acc.get_attr(1, 81) == 0 and acc.get_attr(1, 67) >= 1, 'journey: master key exchanged for key 33')

RL = rogue3d_lottery
s1 = gamedata.table('dlc/rogue3d/server_10_season')[0]; RL._season = lambda: s1
for sid in range(1100, 1200): acc.set_attr(124, sid, 0)
acc.set_attr(1, 57, 10); acc.set_attr(124, 1049, 0)
_, lot = call('Rogue3D_GetSeasonLotteryAward', {'nIndex': 1, 'nTimes': 10})
check(len(lot['tbAwardList']) == 10 and acc.get_attr(1, 57) == 0, 'rogue3d lottery: ten draws for ten tickets')
check(RL.season_drops(Ctx(), 30) == [[4, 1, 21, 1, 20]] and RL.season_drops(Ctx(), 5) == [], 'rogue3d lottery: run tickets capped at 20 a day')

VM = vircapture_missions
ms = VM.rows()
for r in ms: acc.set_attr(133, r['MissionID'], 0); acc.set_attr(133, 40000 + r['MissionID'], 0)
acc.set_attr(133, 39999, 0)
VM.refresh(Ctx())
rep = [r for r in ms if r.get('RefreshRule')]
one = [r for r in ms if not r.get('RefreshRule') and acc.get_attr(133, r['MissionID'])]
check(all(acc.get_attr(133, r['MissionID']) >> 1 >= (r.get('CheckValue') or 1) for r in rep) and len(one) == 3, f'vircapture missions: {len(rep)} repeating ones done, 3 one-time ones today')
m0 = rep[0] if rep else one[0]
_, vg = call('AchievementVirCapture_GetReward', {'nId': m0['MissionID'] * 1000 + 133})
_, vg2 = call('AchievementVirCapture_GetReward', {'nId': m0['MissionID'] * 1000 + 133})
check(vg['tbRewards'] and not vg2['tbRewards'], 'vircapture missions: reward once')

yr = int(gamedata.table('riki/wishmail')[0]['Id'])
acc.set_attr(155, yr, 0)
_, bm = call('Activity_BirthdayMail_Gain', yr)
check(bm == {} and acc.get_attr(155, yr) == 1, f'birthday letter {yr} received')

RU = rogue3d_uav
for sid in range(3101, 3366): acc.set_attr(124, sid, 0)
_, bb2 = call('Rogue3DScoreModel_BuffLevelSettlement', {'nBattleId': 1, 'nWaves': 9, 'tbSaveBuff': []})
pp = RU.parts(Ctx())
check(len(bb2['tbUavPart']) == 17 and len(pp) == 17 and acc.get_attr(124, 3101) == 1 and acc.get_attr(124, 3104) == 17, f'drone: 17 parts from 9 waves, drone and core given')
i0 = bb2['tbUavPart'][0]; t0 = RU._part_row(pp[i0]['part'])['Type']
_, eq = call('Rogue3DUav_Equip', {'nIdx': i0, 'nSlotIdx': 1})
check(RU.parts(Ctx())[i0]['slot'] == 1, 'drone: part fitted in slot 1')
q1 = [i for i, p in RU.parts(Ctx()).items() if RU._part_row(p['part'])['Quality'] == 1 and not p['slot']][:4]
if len(q1) == 4:
    _, mg = call('Rogue3DUav_Merge', q1)
    check(mg['nIdx'] is not None and RU._part_row(RU.parts(Ctx())[mg['nIdx']]['part'])['Quality'] == 2 and len(RU.parts(Ctx())) == 14, 'drone: four quality-1 parts merged into a quality-2 one')
_, cc = call('Rogue3DUav_ChangeCore', {'nCoreId': 2})
check(acc.get_attr(124, 3102) == 2, 'drone: core changed')

for sid in list(range(2501, 2701)) + list(range(2801, 2861)) + list(range(2961, 2971)) + [3001]: acc.set_attr(124, sid, 0)
newr = []
for _ in range(5):
    newr += RS.monster_kills(Ctx(), [[1, 50]])
check(RS._read(Ctx(), RS.KILLS, 1, 10) == 250 and RS._read(Ctx(), RS.RIKI, 1, 3) == len(newr) >= 1 and acc.get_attr(124, 3001) == len(newr), f'rogue3d monster archive: 250 kills, {len(newr)} stars')
acc.set_attr(124, 3001, 10)
_, mr = call('Rogue3D_MonsterRikiAward', [1, 2])
check(mr['tbIdList'] == [1] and mr['tbAward'], 'rogue3d monster archive: reward for 10 stars')

# Repression boss runs: score from the level's conditions, kept as the record on request, reset
from snowpeak import levelmodes as LM
boss = next(r for r in gamedata.table('dlc/Repression/level') if int(r.get('Type') or 0) == 1)
ch, df = LM._rep_chapter(boss['ID'])
slot = LM._rep_slot(ch, df)
for sid in (3, 11, 12, 100 + slot): acc.set_attr(31, sid, 0)
acc.set_attr(GID_PASS, boss['ID'], 1)
run = {'nID': boss['ID'], 'nTime': 30, 'nTotalTime': 300, 'tbKill': {'a': 120, 'b': 60}, 'tbHP': {'1': 0.9, '2': 0.8}, 'nTotalDamage': 5, 'nPassNum': 1}
want = LM.rep_boss_score(boss, run)
call('Repression_Chapter_EnterLevel', {'nID': boss['ID'], 'nTeamID': (acc.p.get('Solutions') or [{}])[0].get('Index', 1)})
call('Repression_Chapter_LevelSettlement', run)
check(want > 0 and acc.get_attr(31, 11) == boss['ID'] and acc.get_attr(31, 12) == want, f'repression boss run scored {want} ({boss["Score"]})')
call('Repression_Chapter_LevelScoreSelect', {'nType': False})
check(acc.get_attr(31, 100 + slot) == 0, 'repression: keeping the old record changes nothing')
call('Repression_Chapter_LevelScoreSelect', {'nType': True})
check(acc.get_attr(31, 100 + slot) == want and acc.get_attr(31, 3) == want, 'repression: new record and total score')
call('Repression_Chapter_ResetLevel', {'nChapterID': ch, 'nDifficult': df, 'nLevelID': boss['ID']})
check(acc.get_attr(31, 100 + slot) == 0 and acc.get_attr(31, 3) == 0, 'repression: chapter reset clears its record')

# limited-time character for accounts made after its registration date (beginner guide / activity 556)
from snowpeak import clock, limitedrole
lr = gamedata.table('item/card/limited_time')[0]
lg = [lr['Genre'], lr['Detail'], lr['Particular'], lr['Level']]
created = acc.p.get('CreateTime')
_, old = call('LimitedTime_CheckLimitedRoleGet', {'tbGDPL': lg})
acc.p['CreateTime'] = clock.parse(lr['registrationTime']) + 60
from snowpeak.account import pack_gdpl
for x in [x for x in acc.p['Items'] if x['Template'] in (pack_gdpl(*lg), pack_gdpl(*lr['weapon'][0][:4]))]:
    acc.p['Items'].remove(x); acc.items.pop(x['Id'], None)
_, got = call('LimitedTime_CheckLimitedRoleGet', {'tbGDPL': lg})
_, again = call('LimitedTime_CheckLimitedRoleGet', {'tbGDPL': lg})
_, wget = call('LimitedTime_CheckLimitedWeaponGet', {})
card = next(x for x in acc.p['Items'] if x['Template'] == pack_gdpl(*lg))
check(old == [] and got == [lg + [1]] and again == [] and wget and card.get('Expiration', 0) > clock.now(),
      f'limited character {lg} for a new account only, once, marked limited; its weapon {wget}')
acc.p['CreateTime'] = created

# open-world exploration missions and handbook (events 2-4)
mid = gamedata.table('dlc/darkzone/activity/mission')[0]['ID']
acc.set_attr(98, mid, 0); acc.set_attr(108, 1, 0)
call('DarkZone_TrackingMission', {'nId': mid})
call('DarkZone_CompleteMission', {'nId': mid})
_, ma = call('DarkZone_GetMissionAward', {'nId': mid})
_, mb = call('DarkZone_GetMissionAward', {'nId': mid})
check(ma['tbAwardList'] and mb.get('sErr') and acc.get_attr(98, mid) & 1 and acc.get_attr(16, 12) == 0,
      'explore mission: tracked, completed, paid once, tracking cleared')
acc.set_attr(16, 1, 2); acc.set_attr(16, 6, 0); acc.set_attr(16, 7, 0)
for s in range(8, 12): acc.set_attr(16, s, 0)
rewards.grant(Ctx(), (4, 1, 9, 1), 2500)
_, la = call('DarkZone_GetLevelAward', {'tbIdList': [1, 2, 3]})
_, lb = call('DarkZone_GetLevelAward', {'tbIdList': [1, 2, 3]})
check(acc.get_attr(16, 7) == 2 and acc.get_attr(16, 6) == 200 and len(la['tbAwardList']) == 1 and not lb['tbAwardList'],
      f'exploration exp 2500: level 2 (+200), level 2 reward once {la["tbAward"]}')
acc.set_attr(16, 1, 1)
dsid = darkzone._data_id(Ctx(), 11)
acc.set_str_attr(16, dsid, json.dumps({'nDataSimple': 2500}))
_, ex = call('DarkZone_ExchangeData', {'nLevelID': 11})
check(ex['tbReward'] == [[4, 1, 6, 3, 12]] and json.loads(acc.get_str_attr(16, dsid))['nTotalPoint'] == 12,
      f'event 2 world: 2500 data samples exchanged for points {ex}')
hb = gamedata.table('dlc/darkzone/activity/handbook')[0]
_, h1 = call('Handbook_GetAward', {'nIndex': hb['Index']})
_, h2 = call('Handbook_GetAward', {'nIndex': hb['Index']})
check(h1['tbRewards'] and not h2['tbRewards'], 'explorer handbook entry paid once')

print('ALL PASS' if not fails else f'{fails} FAILED'); sys.exit(1 if fails else 0)
