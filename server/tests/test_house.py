"""Dorm tests (House_Request) on a temporary copy of an account file: every request gets a reply name the client
routes, the furniture shop charges and grants, gifts add furniture and affection, rooms take a key card, furniture
swap/fold bits, and parts lying in the dorm.
usage: python -I tests/test_house.py <account.json>
"""
import os, re, shutil, sys, tempfile
os.environ['SNOWPEAK_DATA'] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from snowpeak import house, gamedata, rewards
from snowpeak.account import Account, Sync

tmp = os.path.join(tempfile.mkdtemp(), 'acc.json')
shutil.copy(sys.argv[1], tmp)
acc = Account.load(tmp)
fails = 0

class Ctx:
    def __init__(self):
        self.account, self.session, self.sync, self.lineups, self.dirty, self.reply_api = acc, {}, Sync(), [], False, None

def check(cond, msg):
    global fails
    print(('PASS ' if cond else 'FAIL ') + msg); fails += 0 if cond else 1

def call(**a):
    return house.house_request(Ctx(), a)

def attr(sid):
    return acc.get_attr(101, sid)

script = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'research', 'gamedata', 'v36', 'Game',
                      'Content', 'Script', 'House', 'HouseMessageHandle.lua')
if os.path.exists(script):
    known = set(re.findall(r'^function HouseMessageHandle\.(\w+)', open(script, encoding='utf-8', errors='replace').read(), re.M))
    for name in ('ExchangeGift', 'CollectDrop', 'QuickCollectDrop', 'SetBornArea', 'ChangeFurnitureFoldByTmpId',
                 'MassageSuccess', 'GetPuzzleMapReward', 'GetClipsFromFriend', 'GiveClipToFriend', 'GirlRegister'):
        check(call(FuncName=name)['FuncName'] in known, f'{name} answered with a name the client handles')

acc.set_attr(1, house.FUR_COIN, 1000); acc.set_attr(1, house.GOLD_SID, 2000)
r = call(FuncName='ExchangeGift', Index=251, UseGold=True)
check(r['FuncName'] == 'ExchangeGiftRsp' and r['Award'] == [[8, 23, 11, 3, 1]] and acc.get_attr(1, house.GOLD_SID) == 400,
      f'furniture bought with Gold: {r["Award"]}, Gold left {acc.get_attr(1, house.GOLD_SID)}')
keys0 = (acc.find_stack(*house.KEY_CARD) or {}).get('Count', 0)
r = call(FuncName='ExchangeGift', Index=1001)
check(r['Award'] == [[5, 26, 1, 4, 1]] and acc.get_attr(1, house.FUR_COIN) == 800, 'key card bought with furniture coin')
check(acc.find_stack(*house.KEY_CARD)['Count'] == keys0 + 1, 'key card in the bag')
acc.set_attr(1, house.FUR_COIN, 0)
check(call(FuncName='ExchangeGift', Index=1001)['Award'] == [], 'no purchase without the coin')

lv0 = attr(50)
acc.add_item(8, 1, 1, 3, count=1)
r = call(FuncName='GiveGiftToArea', AreaId=1, tbGDPLN=[[8, 1, 1, 3, 1]])
check(r['FuncName'] == 'GiveGiftToAreaSuccess' and r['AddFurList'] == [101] and r['GiftId'] == 101, 'gift given to a girl')
check(attr(50) != lv0 and (attr(60) >> 3) & 7 >= 1, 'affection and furniture count stored')

r = call(FuncName='SetGroupFurIndex', AreaId=6, GroupId=1, Index=2)
check(r['FuncName'] == 'SetGroupFurSuccess' and (attr(320) & 7) == 2, 'furniture swap stored')
call(FuncName='ChangeFurnitureFoldByTmpId', AreaId=6, TmpId=605, IsFold=False)
check((attr(320) & 7) == 1, 'showing a folded piece makes it the group choice')

girl = next((g for g in range(1, 51) if not 1 <= attr(g * 50 + 1) < 100), 0)
keys = acc.find_stack(*house.KEY_CARD)['Count']
r = call(FuncName='GirlRegister', GirlId=girl, FloorId=2)
room = attr(girl * 50 + 1)
check(1 <= room < 100 and attr(2550 + room) == girl, f'girl {girl} moved into room {room}')
check((acc.find_stack(*house.KEY_CARD) or {}).get('Count', 0) == keys - 1, 'a key card spent')

c = Ctx(); acc.p.pop('HouseDropDay', None); house.drops_on_login(c)
lying = [attr(3000 + i) for i in range(1, 29) if attr(3000 + i)]
check(lying, f'{len(lying)} parts lying in the dorm')
r = call(FuncName='QuickCollectDrop', tbPosIdList=lying)
check(r['FuncName'] == 'QuickGetRandomClipSuccess' and len(r['tbClearList']) == len(lying)
      and not any(attr(3000 + i) for i in range(1, 29)), f'all parts picked up: {r["tbRetClip"]}')

q7 = lambda q: acc.get_attr(7, q)
r = call(FuncName='MassageSuccess', GirlId=1, HardLevel=1, Star=5, IsSuccess=True)
check(r['FuncName'] == 'MassageSuccessRsp' and r['IsSuccess'] and r['HisTime'] and attr(11050 + 39) >= 2,
      f'massage won with 5 stars: room level {attr(10001)} exp {attr(10002)}, difficulty 2 open')
check((attr(11050 + 25) & 7) == 5 and (attr(11050 + 25) >> 3) >= 1, 'massage record stored')
check(call(FuncName='GetGirlMassageHardLevelReward', GirlId=1, HardLevel=1)['tbReward'], 'five-star massage reward')
check(call(FuncName='GetGirlMassageHardLevelReward', GirlId=1, HardLevel=1)['tbReward'] == [], 'not twice')

r = call(FuncName='RouletteEnd', ModeType=1, GirlId=5, IsSuccess=0, Rounds=1, RoundsState=[1, 1, 1])
check(r['FuncName'] == 'RouletteEndRsp' and r['IsSuccess'] == 0 and attr(15151) == 1 and attr(15019) == 1,
      f'water gun story cleared: level {attr(15011)} exp {attr(15012)}')
check(q7(20101) >> 1 >= 1, 'water gun achievement progress')
r = call(FuncName='GetWaterGunAllAchReward')
check(isinstance(r['tbAchsGet'], list) and (q7(20101) & 1), f'water gun achievements claimed {r["tbAchsGet"]}')
check(call(FuncName='GetWaterGunLevelReward', Level=1)['tbReward'] or (attr(15013) >> 1) & 1, 'water gun level reward')

r = call(FuncName='PubGameEnter', nModeType=1, nPlayerNum=2, bIsGuide=False, bHasTry=False, tbBlind=[])
seed = r['nSeed']
check(r['FuncName'] == 'PubGameEnter' and r['nModeType'] == 1 and seed, 'bar game entered')
e0 = attr(16001)
r = call(FuncName='PubGameSettlement', nSeed=seed, bWin=True, nRank=1, tbData={'nScore': 120, 'bNoJoker': True}, tbLog={})
check(r['nExp'] == 100 and attr(16001) == e0 + 100 and (attr(16011) & 0xffff) >= 1, f'bar game settled: {r}')
check(call(FuncName='PubGameSettlement', nSeed=seed, bWin=True, nRank=1)['nExp'] == 100 and attr(16001) == e0 + 100, 'a re-sent settlement counts once')
check(call(FuncName='PubGameGetReward', nLevel=-1)['tbGetLevel'] or (attr(16002) >> 1) & 1, 'bar level rewards')

c = Ctx(); r = house.house_request(c, {'FuncName': 'ThrowGameSettlement', 'nModeType': 1, 'nGirlId': 1, 'nFinishType': 1, 'bFinishGame': False})
check(r is None and c.reply_api is False, 'a challenge step gets no reply')
r = call(FuncName='ThrowGameSettlement', nModeType=1, nGirlId=1, nFinishType=1, nOrderDrink=3, nPrepareDrink=3,
         bFinishGame=True, tbUnlockDrink={'nDrinkIDs': [3]}, ExpResult={'bOrderDrink': [True]})
check(r['FuncName'] == 'ThrowGameSettlement' and r['nAddExp'] >= 200 and attr(17053) >= 1 and attr(17111) >= 1, f'throw settled {r["nAddExp"]}')
check(call(FuncName='GameEnterMainUI')['tblockGirlList'] == [], 'throw: no girl locked')
check(call(FuncName='ThrowGameGetLevelReward', Level=1)['FuncName'] == 'ThrowGameGetReward', 'throw reward reply name')

check(1 in call(FuncName='ArcadeGameEnterMainUI')['tbUnlockGirlList'], 'arcade girls open')
r = call(FuncName='ArcadeGameSettlement', nModeType=1, nFinishRound=6, tbGirlDataList=[1], tbConditionVal=[[1, 2]], tbPropUse=[[1, 3, 2]])
slot = next((attr(18000 + i) for i in range(56, 251) if attr(18000 + i) & 0xffff == 1 | 3 << 8), 0)
check(r['nAddExp'] >= 1200 and attr(18011) >= 6 and (attr(18005) >> 1) & 1 and slot >> 16 >= 2, f'arcade settled {r["nAddExp"]}')
check(call(FuncName='ArcadeGameGetLevelReward', nLevel=-1)['tbGetLevel'], 'arcade level rewards')

from snowpeak import house_puzzle as hp
hp.on_login(Ctx())
check(attr(3062) and attr(3168) >= 0, f'jigsaw: a map ({attr(3062)}) and free rebuilds ({attr(3168)})')
acc.set_attr(101, 3062, 17); acc.set_attr(101, 3063, 1); hp._add_clip(Ctx(), 1, 4)
board = [{'Pos': p, 'ClipId': 1, 'RotId': 1} for p in (0, 2, 20, 22)]
call(FuncName='SavePuzzleMapState', MapState=board)
check(acc.get_str_attr(101, 3061).count('ClipId') == 4, 'jigsaw board saved')
call(FuncName='SavePuzzleMapState', MapState=board + [{'Pos': 11, 'ClipId': 1, 'RotId': 1}])
check(acc.get_str_attr(101, 3061).count('ClipId') == 4, 'an overlapping piece is refused')
n1, coin = hp._owned(Ctx(), 1), acc.get_attr(1, house.FUR_COIN)
r = call(FuncName='GetPuzzleMapReward', MapState=board)
check(r['FuncName'] == 'GetPuzzleRewardSuccess' and acc.get_attr(1, house.FUR_COIN) - coin == 120 and hp._owned(Ctx(), 1) == n1 - 4
      and attr(3062) not in (0, 17) and attr(3063) == 0 and acc.get_str_attr(101, 3061) == '[]', 'full board paid 80 + 40, parts spent, next map')
acc.set_attr(1, house.GOLD_SID, 1000)
call(FuncName='BuyRefreshMapTimes')
check(attr(3063) == 1 and acc.get_attr(1, house.GOLD_SID) == 800, 'an extra analysis bought for 200 Gold')
for c in (2, 3): hp._add_clip(Ctx(), c, 3)
n9 = hp._owned(Ctx(), 9)
check(call(FuncName='ExchangeClip', tbIndex=[{'ClipId': 2, 'Num': 3}, {'ClipId': 3, 'Num': 2}])['GiveNum'] == 1 and hp._owned(Ctx(), 9) == n9 + 1, 'five parts traded for a special one')

from snowpeak import house_life as hl
acc.set_attr(101, 1 * 50, 10 | 0 << 11)
r = call(FuncName='ReadGirlLoveStory', GirlId=1, Index=1)
check(r['FuncName'] == 'ReadGirlLoveStorySuccess' and r['tbReward'] and attr(52) & 2, 'affection story 1 read at level 10, rewards once')
check(call(FuncName='ReadGirlLoveStory', GirlId=1, Index=1)['tbReward'] == [], 'no second reward')
check(call(FuncName='ReadGirlLoveStory', GirlId=1, Index=5)['tbReward'] == [], 'a story above her level stays locked')
lv0 = attr(3100)
house.add_love(Ctx(), 1, 20000)
check(attr(3100) != lv0, f'affection raises the atmosphere ({lv0 & 2047}/{lv0 >> 11} -> {attr(3100) & 2047}/{attr(3100) >> 11})')
acc.set_attr(101, 3100, 5); acc.set_attr(101, 3102, 0); house.level_bonuses(Ctx())
check(attr(3111) & 1023 == 5 and attr(3111) >> 20 == 6, f'atmosphere level 5 bonuses (talk 5%, 6 parts a day): {attr(3111)}')
r = call(FuncName='GetHouseLevelReward', Level=2)
check(r['FuncName'] == 'GetHouseLevelRewardSuccess' and r['tbReward'] and attr(3102) & 4, 'atmosphere level 2 reward')
check(call(FuncName='GetHouseLevelReward', Level=6)['tbReward'] == [], 'a level not reached pays nothing')
acc.p.pop('HouseTalkDay', None); hl.talk_on_login(Ctx())
g = attr(2601)
check(g and attr(g * 50 + 3), f'a daily talk for girl {g}')
if g:
    st = attr(g * 50 + 3)
    r = call(FuncName='DoDailyTalk', GirlId=g)
    check(r['FuncName'] == 'DoDailyTalk' and r['EventId'] == st and r['AddFavor'] >= 500 and not attr(g * 50 + 3), 'daily talk done, affection given')
ring = gamedata.table('house/ring_item')[0]
rewards.grant(Ctx(), ring['tbGDPL'][:4], 1)
r = call(FuncName='SetPlayerRingInfo', RingId=ring['GirlId'], RingPos=3, RingOffset=1)
check(r['FuncName'] == 'SetPlayerRingInfoSuccess' and (attr(3177) >> 10) & 1023 == ring['GirlId'], 'ring worn')
call(FuncName='SetPlayerRingInfo', RingId=ring['GirlId'], RingPos=5, RingOffset=0)
check((attr(3177) >> 10) & 1023 == 0 and attr(3179) & 1023 == ring['GirlId'], 'ring moved to another finger')
call(FuncName='ChangeGirlBeachSuitId', NpcId=1, SuitId=80); check(attr(58) == 80, 'beach outfit')
call(FuncName='ChangeNpcSuitByAreaId', NpcId=1, SuitId=51, AreaId=51); check(attr(74) == 51 | 51 << 16, 'area outfit')
call(FuncName='CustomWallSave', nWallId=1, tbLayout=[[101, 7]]); check(attr(19000) == 101 | 7 << 16 and attr(19001) == 0, 'custom wall saved')
acc.set_attr(101, 50, 50 | 25000 << 11)
r = call(FuncName='GetGirlExLoveReward', GirlId=1)
check(r['tbRewards'] == [[4, 3, 1, 1, 2]] and attr(50) >> 11 == 5000, 'top-level affection traded 2 x 10000')
c = Ctx(); c.scripts = []
house.house_request(c, {'FuncName': 'CompleteStarWishTask', 'Index': 101, 'bShowPop': True})
check(c.scripts and c.scripts[0][0] == 'StarWish_SetStoryQuestCompleted', 'wish-tree step pushes the script the client waits for')
check(call(FuncName='LogHouseStoryFinish', StoryType=3) is None, 'story log gets no reply')

print('ALL PASS' if not fails else f'{fails} FAILED')
sys.exit(1 if fails else 0)
