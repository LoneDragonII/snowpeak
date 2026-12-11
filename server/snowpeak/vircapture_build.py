"""The New Star building sim inside VirCapture (map 326): buildings (group 161), staff (162) and tasks (163).
Client: DLC/VirCapture/VirCaptureBuild.lua, VirCaptureStaff.lua, VirCaptureTask.lua, DLC/Pal/Manage/*.
Buildings (dlc/vircapture/build/building): 161/10000 + id*30 + 1 level, +6..10 attribute levels, +11..15 staff;
map data 161/1000 + map index*100: +1 total operations, +2 today, +3 at this island level, +11..30 global buffs
(buff | count << 16). Staff (vircapture_staff): 162/100 + id*20 + 1 level, +2 flags, +3 building worked in.
Tasks (vircapture_task): 163/id = progress << 1 | rewarded; a finished task keeps its finish time as progress.
Money is the map's cash (operating_data Cashid). Revenue per operation follows the client's base formula
(VirCaptureBuild.lua): income by level, + attribute earnings for each attribute that meets OrginNeed (all three:
+EarningsBonus), - running cost and wages. Building and staff buffs are not applied. Random and money-cost tasks
(DoRandom, DoCheckCostTask) are acknowledged but not dealt yet.
"""
from . import clock, gamedata, rewards
from .handlers import rpc
from .vircapture import _get, _set, _map_start

B_GID, STAFF_GID, TASK_GID = 161, 162, 163
B_MAP, B_DATA, B_LEN, STAFF_DATA, STAFF_LEN = 1000, 10000, 30, 100, 20
BUILD_MAPS = {326: 0}
OFF_ISLAND_LEVEL = 8
CLIENT_COUNTED = {8, 9, 10, 23, 24}                       # task types the client reports with DoSomething

def _t(name):
    return gamedata.table(f'dlc/vircapture/build/{name}')

def _operating(map_id):
    return next((r for r in _t('operating_data') if r.get('Mapid') == map_id), {})

def _bmap(map_id, off):
    return B_MAP + BUILD_MAPS.get(map_id, 0) * 100 + off

def _bdata(bid, off):
    return B_DATA + bid * B_LEN + off

def _sdata(sid, off):
    return STAFF_DATA + sid * STAFF_LEN + off

def _money_sid(map_id):
    return int(_operating(map_id).get('Cashid') or 55) * 2 + 1

def money(ctx, map_id):
    return _get(ctx, _money_sid(map_id), rewards.CURRENCY_GROUP)

def _pay(ctx, map_id, n):
    if money(ctx, map_id) < n:
        return False
    _set(ctx, _money_sid(map_id), money(ctx, map_id) - n, rewards.CURRENCY_GROUP)
    return True

def _building(bid):
    return next((r for r in _t('building') if r.get('ID') == bid), None)

def _staff(sid):
    return next((r for r in _t('vircapture_staff') if r.get('Id') == sid), None)

def _levels_of(s):
    """'1,19,2,38' -> {1: 19, 2: 38}"""
    v = [int(x) for x in str(s or '').split(',') if x.strip().lstrip('-').isdigit()]
    return dict(zip(v[0::2], v[1::2]))

def _at(lst, lvl):
    return (lst or [])[lvl - 1] if 0 < lvl <= len(lst or []) else 0

def island_level(ctx, map_id):
    base = _map_start(ctx, map_id, create=False)
    return _get(ctx, base + OFF_ISLAND_LEVEL) if base else 0

def building_revenue(ctx, b):
    lvl = _get(ctx, _bdata(b['ID'], 1), B_GID)
    if lvl <= 0:
        return 0
    total, wages = [0, 0, 0], 0
    for w in range(1, 6):
        sid = _get(ctx, _bdata(b['ID'], 10 + w), B_GID)
        st = _staff(sid) if sid else None
        slv = _get(ctx, _sdata(sid, 1), STAFF_GID) if st else 0
        if st and slv and _get(ctx, _sdata(sid, 3), STAFF_GID) == b['ID']:
            for i in range(3):
                total[i] += _levels_of(st.get(f'Property0{i + 1}')).get(slv, 0)
            wages += int(_at(st.get('Salary'), slv))
    for i in range(3):
        attr = _at(b.get(f'Attr{i + 1}'), _get(ctx, _bdata(b['ID'], 6 + i), B_GID))
        total[i] += int(attr[0]) if attr else 0
    need = _at(b.get('OrginNeed'), lvl) or [0, 0, 0]
    met = sum(1 for i in range(3) if total[i] >= int(need[i]))
    base = int(_at(b.get('OrginInCome'), lvl))
    if met == 3:
        base = base * (10000 + int(_operating(b['MapID']).get('EarningsBonus') or 0)) // 10000
    return base + int(_at(b.get('AttributeEarnings'), lvl)) * met - int(_at(b.get('OpeCost'), lvl)) - wages

@rpc('VirCaptureBuild_OperateBuilding')
def operate(ctx, a):
    map_id = int((a or {}).get('nMapId') or 0)
    if map_id not in BUILD_MAPS:
        return {'nMapId': map_id, 'sErr': 'tip.BadParam'}
    earned = sum(building_revenue(ctx, b) for b in _t('building') if b.get('MapID') == map_id)
    earned -= int(_at(_operating(map_id).get('Cost'), island_level(ctx, map_id)))
    cap = int(_operating(map_id).get('Max') or 10 ** 9)
    _set(ctx, _money_sid(map_id), max(0, min(cap, money(ctx, map_id) + earned)), rewards.CURRENCY_GROUP)
    for off in (1, 2, 3):
        _set(ctx, _bmap(map_id, off), _get(ctx, _bmap(map_id, off), B_GID) + 1, B_GID)
    return {'nMapId': map_id, 'nRevenue': earned}

@rpc('VirCaptureBuild_UpgradeBuild')
def upgrade_build(ctx, a):
    bid = int((a or {}).get('nId') or 0)
    b = _building(bid)
    lvl = _get(ctx, _bdata(bid, 1), B_GID)
    costs = (b or {}).get('BuildLevel') or []
    if not b or lvl >= len(costs):
        return {'nId': bid, 'sErr': 'tip.BadParam'}
    if not _pay(ctx, b['MapID'], int(costs[lvl])):
        return {'nId': bid, 'sErr': 'tip.NewstarBuildNomoney'}
    _set(ctx, _bdata(bid, 1), lvl + 1, B_GID)
    if lvl == 0:
        for i in range(3):
            if not _get(ctx, _bdata(bid, 6 + i), B_GID):
                _set(ctx, _bdata(bid, 6 + i), 1, B_GID)
    return {'nId': bid, 'nLevel': lvl + 1}

@rpc('VirCaptureBuild_UpgradeAttribute')
def upgrade_attr(ctx, a):
    a = a or {}
    bid, idx = int(a.get('nId') or 0), int(a.get('nAttrIndx') or 0)
    b = _building(bid)
    attr = (b or {}).get(f'Attr{idx}') or []
    lvl = _get(ctx, _bdata(bid, 5 + idx), B_GID) if 1 <= idx <= 5 else 0
    if not b or not attr or lvl <= 0 or lvl >= len(attr):
        return {'nId': bid, 'nAttrIndx': idx, 'sErr': 'tip.BadParam'}
    if not _pay(ctx, b['MapID'], int(attr[lvl][1])):
        return {'nId': bid, 'nAttrIndx': idx, 'sErr': 'tip.NewstarBuildNomoney'}
    _set(ctx, _bdata(bid, 5 + idx), lvl + 1, B_GID)
    return {'nId': bid, 'nAttrIndx': idx, 'nLevel': lvl + 1}

@rpc('VirCaptureBuild_AssignWorker')
def assign_worker(ctx, a):
    """nStaffState 1 = put the staff member in the building (first free slot), otherwise take them out."""
    a = a or {}
    bid, sid, state = int(a.get('nId') or 0), int(a.get('nStaffId') or 0), int(a.get('nStaffState') or 0)
    out = {'nId': bid, 'nStaffId': sid, 'nStaffState': state}
    if not _building(bid) or not _get(ctx, _sdata(sid, 1), STAFF_GID):
        return dict(out, sErr='tip.BadParam')
    old = _get(ctx, _sdata(sid, 3), STAFF_GID)
    if old:                                                   # leave the old post first
        for w in range(1, 6):
            if _get(ctx, _bdata(old, 10 + w), B_GID) == sid:
                _set(ctx, _bdata(old, 10 + w), 0, B_GID)
        _set(ctx, _sdata(sid, 3), 0, STAFF_GID)
    if state == 1:
        slots = min(int(_building(bid).get('MonsNum') or 5), 5)
        free = next((w for w in range(1, slots + 1) if not _get(ctx, _bdata(bid, 10 + w), B_GID)), None)
        if not free:
            return dict(out, sErr='error.condition_limit')
        _set(ctx, _bdata(bid, 10 + free), sid, B_GID); _set(ctx, _sdata(sid, 3), bid, STAFF_GID)
    return out

def hire(ctx, sid):
    if _staff(sid) and not _get(ctx, _sdata(sid, 1), STAFF_GID):
        _set(ctx, _sdata(sid, 1), 1, STAFF_GID)

@rpc('VirCaptureStaff_Recruit')
def recruit(ctx, a):
    sid = int((a or {}).get('nStaffId') or 0)
    row = next((r for r in _t('recruitment_staff') if r.get('StaffID') == sid), None)
    if not row or _get(ctx, _sdata(sid, 1), STAFF_GID):
        return {'nStaffId': sid, 'sErr': 'tip.BadParam'}
    if row.get('Finishtaskid') and not _get(ctx, int(row['Finishtaskid']), TASK_GID) & 1:
        return {'nStaffId': sid, 'sErr': 'error.condition_limit'}
    if not _pay(ctx, int(row.get('Mapid') or 326), int(row.get('Money') or 0)):
        return {'nStaffId': sid, 'sErr': 'tip.NewstarBuildNomoney'}
    hire(ctx, sid)
    return {'nStaffId': sid}

@rpc('VirCaptureStaff_Upgrade')
def staff_upgrade(ctx, a):
    a = a or {}
    map_id, sid = int(a.get('nMapId') or 326), int(a.get('nStaffId') or 0)
    st, lvl = _staff(sid), _get(ctx, _sdata(sid, 1), STAFF_GID)
    if not st or lvl <= 0 or lvl >= int(st.get('MaxLevel') or 1) or lvl > len(st.get('Consume') or []):
        return {'nStaffId': sid, 'sErr': 'tip.BadParam'}
    if not _pay(ctx, map_id, int(st['Consume'][lvl - 1])):
        return {'nStaffId': sid, 'sErr': 'tip.NewstarBuildNomoney'}
    _set(ctx, _sdata(sid, 1), lvl + 1, STAFF_GID)
    return {'nStaffId': sid, 'nLevel': lvl + 1}

def _task(tid):
    return next((r for r in _t('vircapture_task') if r.get('ID') == tid), None)

@rpc('VirCaptureTask_DoSomething')
def task_do(ctx, a):
    a = a or {}
    tid = int(a.get('nCheckTaskId') or 0)
    if _task(tid) and not _get(ctx, tid, TASK_GID) & 1:
        _set(ctx, tid, int(clock.now()) << 1, TASK_GID)
    return {'nTaskId': tid, 'nType': a.get('nType')}

def _apply(ctx, rw, got):
    kind = rw[0] if rw else 0
    if kind == 1 and len(rw) >= 6 and rewards.grant(ctx, rw[1:5], rw[5]):
        got.append(rw[1:6])
    elif kind == 2 and len(rw) >= 3:                       # a global buff on the map
        map_id, buff = int(rw[1]), int(rw[2])
        for off in range(11, 31):
            cur = _get(ctx, _bmap(map_id, off), B_GID)
            if cur & 0xffff in (0, buff):
                _set(ctx, _bmap(map_id, off), buff | ((cur >> 16) + 1) << 16, B_GID)
                break
    elif kind == 3 and len(rw) >= 2:                       # the island levels up
        base = _map_start(ctx, int(rw[1]))
        if base:
            _set(ctx, base + OFF_ISLAND_LEVEL, _get(ctx, base + OFF_ISLAND_LEVEL) + int(rw[2] if len(rw) > 2 else 1))
            _set(ctx, _bmap(int(rw[1]), 3), 0, B_GID)
    elif kind == 4 and len(rw) >= 2:                       # a staff member joins for free
        hire(ctx, int(rw[1]))

@rpc('VirCaptureTask_GetReward')
def task_reward(ctx, a):
    tid = int((a or {}).get('nId') or 0)
    t, v = _task(tid), _get(ctx, tid, TASK_GID)
    if not t or v & 1:
        return {'nId': tid, 'sError': 'tip.BadParam'}
    if any(not _get(ctx, int(p), TASK_GID) & 1 for p in t.get('PreID') or []):
        return {'nId': tid, 'sError': 'error.condition_limit'}
    if t.get('Type') in CLIENT_COUNTED and (v >> 1) < int(t.get('CheckValue') or 1):
        return {'nId': tid, 'sError': 'achievement.NotFinished'}
    got = []
    for rw in t.get('Rewards') or []:
        _apply(ctx, rw, got)
    _set(ctx, tid, (max(v >> 1, int(clock.now())) << 1) | 1, TASK_GID)
    return {'nId': tid, 'tbRewards': got}

@rpc('VirCaptureTask_DoRandom')
def task_random(ctx, a):
    return {'nMapId': int((a or {}).get('nMapId') or 0)}

@rpc('VirCaptureTask_DoGiveUp')
def task_give_up(ctx, a):
    tid = int((a or {}).get('nMissionId') or 0)
    if _task(tid) and not _get(ctx, tid, TASK_GID) & 1:
        _set(ctx, tid, 0, TASK_GID)
    return {'nMissionId': tid}

@rpc('VirCaptureTask_DoCheckCostTask')
def task_cost(ctx, a):
    return {'nMapId': int((a or {}).get('nMapId') or 0)}
