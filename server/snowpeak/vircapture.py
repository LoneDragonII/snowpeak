"""VirCapture (open-world creature capture, "Pal" maps): client DLC/VirCapture/VirCapture*.lua, UMG/VirCapture/*.
Attribute group 128 (VirCapture.lua): 1 period (dlc/vircapture/timelist; of the open ones the latest start, so an
event's own re-dated period wins over the permanent one),2 exp in level, 3 capture level, 4 storage
red dot, 5 creatures in storage, 8 exp today, 9 season, 11-20 creatures caught today per colour, 101-120 level rewards
taken, 121-140 collection rewards taken (bit n % 30 of start + n // 30), 98 the day those counters belong to (ours);
map data from 10000: 3 maps x 3000 (+1 map id, +2 round, +3..6 position and facing, +7 day/night, +8 map level,
+11..15 boss picked per boss spot; +51.. patrol points; +1001.. other points as bits; +1501.. materials);
point state 0 untouched, 1 flagged, 2 done. Attribute group 135: creatures caught per collection entry (RikiId).
String attribute 57/1: the creatures in the team (JSON id list).
Creatures are monster cards (genre 18) with Enhance.Affixs = 8 (key, value) pairs: attack, defence, health
(attribute pool id, grade 1-3), skills 1-3 (skill id, level), chips 1-2 (chip id, level), rolled from the card's
pools (item/templates/monster_card, dlc/vircapture/attributepool, skillpool + skilllist Group, chippool).
Regions (dlc/vircapture/<map>/region_info): Rewards1 the creature caught there, Rewards2 items, Rewards3 a drop id.
"""
import json, random
from . import clock, gamedata, rewards
from .handlers import rpc

GID, RIKI_GID, STR_GID = 128, 135, 57
S_ACT, S_EXP, S_LEVEL, S_RED, S_BAG, S_DAILY_EXP, S_SEASON, S_DAY = 1, 2, 3, 4, 5, 8, 9, 98
COLOR_START, LEVEL_AWARD, RIKI_AWARD = 11, 101, 121
MAP_START, MAP_LEN, MAX_MAP = 10000, 3000, 3
OFF_MAP, OFF_TURN, OFF_POS, OFF_DAYNIGHT, OFF_BOSS = 1, 2, 3, 7, 11
PATROL_START, OTHER_START, MATERIAL_START = 51, 1001, 1501
MAX_PATROL, MAX_OTHER, MIN_MATERIAL, MAX_MATERIAL = 500, 2500, 50000, 51500
EXP_ITEM = (4, 1, 6, 8)
DONE = 2

def _get(ctx, sid, gid=GID):
    return ctx.account.get_attr(gid, sid)

def _set(ctx, sid, v, gid=GID):
    v = int(v) & 0xffffffff
    if ctx.account.get_attr(gid, sid) != v:
        ctx.account.set_attr(gid, sid, v); ctx.sync.attr(gid, sid, v); ctx.dirty = True

def _signed(v):
    return v - (1 << 32) if v >= 1 << 31 else v

def _open_rows(table):
    now = clock.now()
    return [r for r in gamedata.table(table) if (clock.parse(r.get('StartTime')) or 0) <= now < (clock.parse(r.get('EndTime')) or 2 ** 40)]

def period():
    rows = _open_rows('dlc/vircapture/timelist')
    return max(rows, key=lambda r: (clock.parse(r.get('StartTime')) or 0, r['Id'])) if rows else None

def _period_row(ctx):
    return next((r for r in gamedata.table('dlc/vircapture/timelist') if r.get('Id') == _get(ctx, S_ACT)), None) or period() or {}

def _today():
    from . import quests
    return quests.period_keys()[0] & 0xffffffff

def on_login(ctx):
    row = period()
    if row:
        _set(ctx, S_ACT, int(row['Id']))
    if _get(ctx, S_DAY) != _today():
        _set(ctx, S_DAY, _today()); _set(ctx, S_DAILY_EXP, 0)
        for c in range(COLOR_START, COLOR_START + 10):
            _set(ctx, c, 0)

@rpc('VirCapture_CheckOpenAct')
def check_open(ctx, a):
    row = period()
    if not row:
        return {'bOpen': False}
    on_login(ctx)
    from . import vircapture_missions
    vircapture_missions.refresh(ctx)
    out = {'bOpen': True, 'nId': int(row['Id']), 'nStartTime': clock.parse(row.get('StartTime')), 'nEndTime': clock.parse(row.get('EndTime'))}
    seasons = _open_rows('dlc/vircapture/season')
    if seasons:
        s = max(seasons, key=lambda r: r['Id'])
        _set(ctx, S_SEASON, int(s['Id']))
        out['tbSeason'] = {'nId': int(s['Id']), 'nStartTime': clock.parse(s.get('StartTime')), 'nEndTime': clock.parse(s.get('EndTime'))}
    return out

# ---------- maps ----------
def _map_folder(map_id):
    r = next((r for r in gamedata.table('dlc/vircapture/captureregion') if r.get('Id') == map_id), None)
    return (r or {}).get('LevelRegionName')

def region(map_id, region_id):
    folder = _map_folder(map_id)
    if not folder:
        return None
    return next((r for r in gamedata.table(f'dlc/vircapture/{folder}/region_info') if r.get('Id') == region_id), None)

def _map_start(ctx, map_id, create=True):
    free = None
    for i in range(MAX_MAP):
        base = MAP_START + i * MAP_LEN
        got = _get(ctx, base + OFF_MAP)
        if got == map_id:
            return base
        if not got and free is None:
            free = base
    if create and free is not None and map_id > 0:
        _set(ctx, free + OFF_MAP, map_id)
        return free
    return None

def _point_slot(base, pid):
    """(attribute, bit or None) of a map point."""
    if 0 < pid <= MAX_PATROL:
        return base + PATROL_START - 1 + pid, None
    if pid <= MAX_OTHER:
        p = pid - MAX_PATROL
        return base + OTHER_START + p // 30, p % 30
    if MIN_MATERIAL < pid <= MAX_MATERIAL:
        return base + MATERIAL_START - 1 + (pid - MIN_MATERIAL), None
    return None, None

def point(ctx, map_id, pid):
    base = _map_start(ctx, map_id, create=False)
    sid, bit = _point_slot(base, pid) if base else (None, None)
    if not sid:
        return 0
    v = _get(ctx, sid)
    return v >> bit & 1 if bit is not None else v

def set_point(ctx, map_id, pid, state):
    base = _map_start(ctx, map_id)
    sid, bit = _point_slot(base, pid) if base else (None, None)
    if not sid:
        return
    if bit is None:
        _set(ctx, sid, state)
    else:
        _set(ctx, sid, _get(ctx, sid) | 1 << bit if state else _get(ctx, sid) & ~(1 << bit))

def _roll_bosses(ctx, map_id, base):
    folder = _map_folder(map_id)
    rows = gamedata.table(f'dlc/vircapture/{folder}/boss') if folder else []
    for bid in sorted({int(r['Id']) for r in rows if r.get('Id')})[:5]:
        opts = [r for r in rows if r.get('Id') == bid]
        pick = random.choices(opts, weights=[max(1, int(r.get('Weight') or 1)) for r in opts])[0]
        _set(ctx, base + OFF_BOSS - 1 + bid, int(pick.get('IndexId') or 1))

def _boss_for(ctx, map_id, region_id):
    folder = _map_folder(map_id)
    rows = gamedata.table(f'dlc/vircapture/{folder}/boss') if folder else []
    bid = next((int(r['Id']) for r in rows if r.get('RegionId') == region_id), None)
    base = _map_start(ctx, map_id, create=False)
    if not bid or not base:
        return None
    idx = _get(ctx, base + OFF_BOSS - 1 + bid) or 1
    return next((r for r in rows if r.get('Id') == bid and r.get('IndexId') == idx), None)

@rpc('VirCaptureLevel_EnterLevel')
def enter(ctx, a):
    a = a or {}
    map_id = int(a.get('nLevelID') or 0)
    base = _map_start(ctx, map_id)
    if not base:
        return {'sErr': 'ui.TxtNotOpen'}
    if not _get(ctx, base + OFF_TURN):
        _set(ctx, base + OFF_TURN, 1); _roll_bosses(ctx, map_id, base)
    seed = random.randint(1, 99999)
    ctx.session['vircapture'] = {'map': map_id, 'seed': seed}
    return {'nSeed': seed, 'nLevelID': map_id}

@rpc('VirCaptureLevel_LevelSettlement')
def settlement(ctx, a):
    ctx.session.pop('vircapture', None)
    from . import quests
    quests.event(ctx, 14)
    return {'nLevelID': int((a or {}).get('nLevelID') or 0)}

@rpc('VirCaptureLevel_SavePos')
def save_pos(ctx, a):
    a = a or {}
    base = _map_start(ctx, int(a.get('nLevelID') or 0))
    if base:
        for off, k in enumerate(('nPosX', 'nPosY', 'nPosZ', 'nToward')):
            _set(ctx, base + OFF_POS + off, int(float(a.get(k) or 0)))
    return {}

@rpc('VirCaptureLevel_ChangeFlag')
def change_flag(ctx, a):
    a = a or {}
    map_id, rid = int(a.get('nLevelID') or 0), int(a.get('nRegionId') or 0)
    if a.get('bClean'):
        set_point(ctx, map_id, rid, 0)
    elif point(ctx, map_id, rid) < DONE:
        set_point(ctx, map_id, rid, 1)
    return {'nLevelID': map_id, 'nRegionId': rid, 'bClean': bool(a.get('bClean')), 'nState': point(ctx, map_id, rid)}

@rpc('VirCapture_SwitchDayNight')
def day_night(ctx, a):
    map_id = int((a or {}).get('nMapId') or 0)
    base = _map_start(ctx, map_id)
    if base:
        _set(ctx, base + OFF_DAYNIGHT, 2 if _get(ctx, base + OFF_DAYNIGHT) in (0, 1) else 1)
    return {'nMapId': map_id}

# ---------- exp and level ----------
def _levels():
    return {int(r['Level']): r for r in gamedata.table('dlc/vircapture/levellist') if r.get('Level')}

def add_exp(ctx, n):
    """Capture exp, with the level's catch-up bonus (ExpUp) and the period's daily cap (timelist MaxExp)."""
    levels = _levels()
    lvl, exp = max(1, _get(ctx, S_LEVEL)), _get(ctx, S_EXP)
    up = float(levels.get(lvl, {}).get('ExpUp') or 0)
    n = int(n * up) if up > 1 else int(n)
    cap = int(_period_row(ctx).get('MaxExp') or 0)
    if cap:
        n = max(0, min(n, cap - _get(ctx, S_DAILY_EXP)))
    if n <= 0:
        return 0
    _set(ctx, S_DAILY_EXP, _get(ctx, S_DAILY_EXP) + n)
    exp += n
    top = max(levels, default=1)
    while lvl < top and exp >= int(levels[lvl].get('Exp') or 0) > 0:
        exp -= int(levels[lvl]['Exp']); lvl += 1
    _set(ctx, S_LEVEL, lvl); _set(ctx, S_EXP, exp if lvl < top else min(exp, int(levels[top].get('Exp') or exp)))
    return n

# ---------- creatures ----------
def _card(g):
    return next((r for r in gamedata.table('item/templates/monster_card')
                 if (r['Genre'], r['Detail'], r['Particular'], r['Level']) == tuple(g[:4])), None)

def _pick(weights):
    opts = [(int(k), int(w)) for k, w in (weights or []) if int(w) > 0]
    return random.choices([k for k, _ in opts], weights=[w for _, w in opts])[0] if opts else 0

def roll_affixes(card):
    pools = {int(r['Id']): r for r in gamedata.table('dlc/vircapture/attributepool')}
    out = []
    for key in ('AttackRandomId', 'DefenseRandomId', 'HealthRandomId'):
        pid = int(random.choice(card.get(key) or [1]))
        p = pools.get(pid) or {}
        lv = p.get('LevelList') or [1]
        w = [int(x[1]) for x in p.get('AttributeList') or []][:len(lv)] or [1] * len(lv)
        out += [pid, int(random.choices(lv, weights=w + [1] * (len(lv) - len(w)))[0])]
    sp = next((r for r in gamedata.table('dlc/vircapture/skillpool') if r.get('Id') == int(random.choice(card.get('SkillRandomId') or [1]))), {})
    skills, used = [], set()
    for key in ('RandomId1', 'RandomId2', 'RandomId3'):
        group = _pick(sp.get(key)) if sp.get(key) else 0
        cand = [int(r['Id']) for r in gamedata.table('dlc/vircapture/skilllist') if group and group in (r.get('Group') or []) and int(r['Id']) not in used]
        sid = random.choice(cand) if cand else 0
        used.add(sid)
        skills += [sid, 1 if sid else 0]
    out += skills
    cp = next((r for r in gamedata.table('dlc/vircapture/chippool') if r.get('Id') == int(random.choice(card.get('ChipRandomId') or [0]) or 0)), {})
    for key in ('RandomId1', 'RandomId2'):
        cid = _pick(cp.get(key))
        out += [cid, 1 if cid else 0]
    return out

def new_creature(ctx, g, flag=0):
    card = _card(g)
    if not card:
        return None
    it = ctx.account.add_item(*[int(x) for x in g[:4]], count=1, enhance={'Level': 1, 'Affixs': roll_affixes(card)})
    it['Flag'] = flag
    ctx.sync.item(it)
    rid = int(card.get('RikiId') or 0)
    if rid:
        _set(ctx, rid, _get(ctx, rid, RIKI_GID) + 1, RIKI_GID)
    _set(ctx, S_BAG, _get(ctx, S_BAG) + 1)
    return it

def _bag_full(ctx):
    return _get(ctx, S_BAG) >= int(_period_row(ctx).get('BagLimit') or 200)

def _color_full(ctx, color):
    lim = dict((int(c), int(n)) for c, n in _period_row(ctx).get('ColorLimit') or [])
    return color in lim and _get(ctx, COLOR_START + color - 1) >= lim[color]

@rpc('VirCaptureLevel_SaveCapture')
def save_capture(ctx, a):
    a = a or {}
    map_id, rid = int(a.get('nLevelID') or 0), int(a.get('nRegionId') or 0)
    reg = region(map_id, rid) or {}
    g = reg.get('Rewards1')
    if reg.get('PalType') == 2:
        g = (_boss_for(ctx, map_id, rid) or {}).get('Boss')
    card = _card(g) if g and len(g) >= 4 else None
    if not card:
        return {'sErr': 'error.BadParam', 'nRegionId': rid}
    if _bag_full(ctx):
        return {'sErr': 'vircapture.vircapture_base22', 'nRegionId': rid}
    color = int(card.get('Color') or 0)
    if _color_full(ctx, color):
        return {'sErr': 'error.condition_limit', 'nColor': color, 'nRegionId': rid}
    it = new_creature(ctx, g)
    _set(ctx, COLOR_START + color - 1, _get(ctx, COLOR_START + color - 1) + 1)
    add_exp(ctx, int(card.get('Exp') or 0))
    set_point(ctx, map_id, rid, DONE)
    _set(ctx, S_RED, 1)
    from . import quests
    quests.event(ctx, 14)
    return {'nRegionId': rid, 'nLevelID': map_id, 'tbGDPL': list(g[:4]), 'nAddItemId': it['Id'], 'tbRewards': []}

@rpc('VirCaptureLevel_SaveFightData')
def save_fight(ctx, a):
    """A creature beaten, a chest opened, a task done: the region's items (Rewards2) and drop (Rewards3)."""
    a = a or {}
    map_id, rid = int(a.get('nLevelID') or 0), int(a.get('nRegionId') or 0)
    reg = region(map_id, rid)
    if not reg:
        return {'nRegionId': rid, 'tbRewards': []}
    got = []
    for x in reg.get('Rewards2') or []:
        if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4]):
            got.append(x[:5])
    if reg.get('Rewards3'):
        got += rewards.roll_and_grant(ctx, [int(reg['Rewards3'])], 1, random.Random()) or []
    if reg.get('RegionType', 1) > 1:
        set_point(ctx, map_id, rid, DONE)
    return {'nRegionId': rid, 'nLevelID': map_id, 'tbRewards': got}

@rpc('VirCapture_ChangeBagRedFlag')
def bag_red(ctx, a):
    _set(ctx, S_RED, 1 if (a or {}).get('bFlag') else 0)
    return {}

def _formation(ctx):
    try:
        v = json.loads(ctx.account.get_str_attr(STR_GID, 1) or '[]')
        return [int(i) for i in v] if isinstance(v, list) else []
    except ValueError:
        return []

def _cost(ctx, iid):
    it = ctx.account.item(iid)
    card = _card(_gdpl(it)) if it else None
    return int((card or {}).get('CostValue') or 0)

def _gdpl(it):
    t = int(it['Template'])
    return (t & 0xffff, t >> 16 & 0xffff, t >> 32 & 0xffff, t >> 48 & 0xffff)

@rpc('VirCapture_ChangeFormation')
def change_formation(ctx, a):
    a = a or {}
    nid, out_id = int(a.get('nId') or 0), int(a.get('nUnloadId') or 0)
    team = [i for i in _formation(ctx) if ctx.account.item(i) and i != out_id]
    added = False
    if nid and nid not in team and ctx.account.item(nid):
        lv = _levels().get(max(1, _get(ctx, S_LEVEL)), {})
        if len(team) >= int(lv.get('Num') or 1) or sum(_cost(ctx, i) for i in team) + _cost(ctx, nid) > int(lv.get('MaxCost') or 999):
            return {'sErr': 'vircapture.vircapture_base02'}
        team.append(nid); added = True
    s = json.dumps(team)
    ctx.account.set_str_attr(STR_GID, 1, s); ctx.sync.str_attr(STR_GID, 1, s); ctx.dirty = True
    return {'nId': nid, 'nUnloadId': out_id, 'bAdd': added}

@rpc('VirCapture_SetLock')
def set_lock(ctx, a):
    a = a or {}
    it = ctx.account.item(int(a.get('MonsterId') or 0))
    if it:
        it['Flag'] = (int(it.get('Flag') or 0) | 2) if a.get('bLock') else (int(it.get('Flag') or 0) & ~2)
        ctx.sync.item(it); ctx.dirty = True
    return {'MonsterId': a.get('MonsterId'), 'bLock': bool(a.get('bLock'))}

@rpc('VirCapture_UpgradeLevel')
def upgrade_skill(ctx, a):
    """Raise one of a creature's skills a level: skilllist CostId -> skillcost Level<next> items."""
    a = a or {}
    it, sid = ctx.account.item(int(a.get('nId') or 0)), int(a.get('nSkillId') or 0)
    aff = list(((it or {}).get('Enhance') or {}).get('Affixs') or [])
    pos = next((i for i in (6, 8, 10) if i + 1 < len(aff) and aff[i] == sid and sid), None)
    skill = next((r for r in gamedata.table('dlc/vircapture/skilllist') if r.get('Id') == sid), None)
    if pos is None or not skill or aff[pos + 1] >= int(skill.get('MaxLevel') or 1):
        return {'sErr': 'tip.weapon_max_level'}
    cost = next((r for r in gamedata.table('dlc/vircapture/skillcost') if r.get('Id') == int(skill.get('CostId') or 1)), {}).get(f'Level{aff[pos + 1]}') or []
    for x in cost:
        st = ctx.account.find_stack(*x[:4])
        if not st or int(st.get('Count', 0)) < x[4]:
            return {'sErr': 'tip.NotEnoughItem'}
    for x in cost:
        rewards.take(ctx, x[:4], x[4])
    aff[pos + 1] += 1
    it['Enhance']['Affixs'] = aff
    ctx.sync.item(it); ctx.dirty = True
    return {'nId': it['Id'], 'nSkillId': sid, 'nLevel': aff[pos + 1]}

@rpc('VirCapture_GachaMonster')
def gacha(ctx, a):
    """Creature draw (gachapool Cost per draw): a creature already in the collection (UnlockWeight) or a new one."""
    pool = (_open_rows('dlc/vircapture/gachapool') or [None])[-1]
    if not pool:
        return {'sErr': 'ui.TxtNotOpen'}
    n = 10 if (a or {}).get('bTen') else 1
    cost = pool.get('Cost') or []
    if len(cost) >= 5:
        st = ctx.account.find_stack(*cost[:4])
        if not st or int(st.get('Count', 0)) < cost[4] * n:
            return {'sErr': 'tip.NotEnoughItem'}
    if _get(ctx, S_BAG) + n > int(_period_row(ctx).get('BagLimit') or 200):
        return {'sErr': 'vircapture.vircapture_base22'}
    if len(cost) >= 5:
        rewards.take(ctx, cost[:4], cost[4] * n)
    rows = gamedata.table(f"dlc/vircapture/pool/{pool.get('PoolFile') or 'pool01'}")
    known = [r for r in rows if _get(ctx, int((_card(r['GDPL']) or {}).get('RikiId') or 0), RIKI_GID)]
    new = [r for r in rows if r not in known]
    got = []
    for _ in range(n):
        side = known if known and (not new or random.randint(1, int(pool.get('UnlockWeight') or 1) + int(pool.get('LockWeight') or 0)) <= int(pool.get('UnlockWeight') or 1)) else new
        r = random.choices(side, weights=[max(1, int(x.get('Weight') or 1)) for x in side])[0]
        if new_creature(ctx, r['GDPL']):
            got.append(list(r['GDPL'][:4]) + [1])
    _set(ctx, S_RED, 1)
    return {'tbAwardList': got}

# ---------- rewards ----------
def _flag(ctx, start, i):
    return _get(ctx, start + i // 30) >> (i % 30) & 1

def _set_flag(ctx, start, i):
    _set(ctx, start + i // 30, _get(ctx, start + i // 30) | 1 << (i % 30))

def _grant_all(ctx, rw):
    return [x[:5] for x in rw or [] if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4])]

@rpc('VirCapture_GetLevelAward')
def level_award(ctx, a):
    levels, got = _levels(), []
    for lv in (a or {}).get('tbIdList') or []:
        lv = int(lv)
        if lv in levels and lv <= _get(ctx, S_LEVEL) and not _flag(ctx, LEVEL_AWARD, lv):
            _set_flag(ctx, LEVEL_AWARD, lv); got += _grant_all(ctx, levels[lv].get('Rewards'))
    return {'tbAwardList': got}

def collected(ctx):
    riki = {int(c['RikiId']) for c in gamedata.table('item/templates/monster_card') if c.get('RikiId')}
    return sum(1 for r in riki if _get(ctx, r, RIKI_GID))

@rpc('VirCapture_GetRikiAward')
def riki_award(ctx, a):
    have, got = collected(ctx), []
    rows = {int(r['Id']): r for r in gamedata.table('dlc/vircapture/rikiawardlist') if r.get('Id')}
    for i in (a or {}).get('tbIdList') or []:       # reward ids (claim all) or, from a single row, its point count
        r = rows.get(int(i)) or next((x for x in rows.values() if x.get('Point') == int(i)), None)
        if r and not _flag(ctx, RIKI_AWARD, int(r['Id'])) and have >= int(r.get('Point') or 0):
            _set_flag(ctx, RIKI_AWARD, int(r['Id'])); got += _grant_all(ctx, r.get('Rewards'))
    return {'tbAwardList': got}

# ---------- tower (dlc/vircapture/tower, tower_chapter) and trial (trial, trial_timelist) ----------
from .handlers import GID_LEVEL, GID_PASS  # noqa: E402
TOWER_STAR, S_TRIAL_ACT, S_TRIAL_POINTS = 141, 6, 7

def _tower(lid):
    return next((r for r in gamedata.table('dlc/vircapture/tower') if r.get('ID') == lid), None)

@rpc('VirCaptureTower_EnterLevel')
def tower_enter(ctx, a):
    seed = random.randint(1, 99999)
    ctx.session['vctower'] = {'id': int((a or {}).get('nID') or 0), 'seed': seed}
    return {'nSeed': seed}

@rpc('VirCaptureTower_LevelFail')
def tower_fail(ctx, a):
    ctx.session.pop('vctower', None)
    return {}

@rpc('VirCaptureTower_LevelSettlement')
def tower_settlement(ctx, a):
    a = a or {}
    ctx.session.pop('vctower', None)
    lid = int(a.get('nID') or 0)
    lv = _tower(lid)
    if not lv:
        return []
    acc, award = ctx.account, []
    if acc.get_attr(GID_PASS, lid) == 0:
        award = rewards.roll_and_grant(ctx, lv.get('FirstDropID'), 1, random.Random()) or []
    _set(ctx, lid, acc.get_attr(GID_PASS, lid) + 1, GID_PASS)
    _set(ctx, lid, acc.get_attr(GID_LEVEL, lid) | (int(a.get('nStar') or 0) & 0xff) | 1 << 8, GID_LEVEL)
    from . import quests
    quests.event(ctx, 14); quests.event(ctx, 2, 1, ('lvl', lid))
    return award

def chapter_stars(ctx, chapter):
    return sum(bin(ctx.account.get_attr(GID_LEVEL, int(l)) & 0xff).count('1') for l in chapter.get('Level') or [])

@rpc('VirCaptureTower_GetStarAward')
def tower_star_award(ctx, a):
    """Chapter star rewards (tower_chapter StarAward {stars, items}); nIndex -1 = every one reached."""
    a = a or {}
    cid, diff, idx = int(a.get('nChapterId') or 0), int(a.get('nDifficult') or 0), int(a.get('nIndex') or -1)
    ch = next((r for r in gamedata.table('dlc/vircapture/tower_chapter') if r.get('ID') == cid and r.get('Difficult') == diff), None)
    if not ch:
        return {'tbAwardList': []}
    stars, got = chapter_stars(ctx, ch), []
    sid = TOWER_STAR + cid - 1
    for i, (need, items) in enumerate(ch.get('StarAward') or [], 1):
        if (idx in (-1, 0) or idx == i) and stars >= int(need) and not _get(ctx, sid) >> i & 1:
            _set(ctx, sid, _get(ctx, sid) | 1 << i); got += _grant_all(ctx, items)
    return {'nChapterId': cid, 'nDifficult': diff, 'nIndex': idx, 'tbAwardList': got}

def trial_period():
    rows = _open_rows('dlc/vircapture/trial_timelist')
    return max(rows, key=lambda r: r['Id']) if rows else None

@rpc('VirCaptureTrial_EnterLevel')
def trial_enter(ctx, a):
    row = trial_period()
    if row and _get(ctx, S_TRIAL_ACT) != int(row['Id']):
        _set(ctx, S_TRIAL_ACT, int(row['Id'])); _set(ctx, S_TRIAL_POINTS, 0)
    seed = random.randint(1, 99999)
    ctx.session['vctrial'] = {'id': int((a or {}).get('nID') or 0), 'seed': seed}
    return {'nSeed': seed}

@rpc('VirCaptureTrial_LevelFail')
def trial_fail(ctx, a):
    ctx.session.pop('vctrial', None)
    return {}

def trial_score(lv, damage):
    """trial Score {2, {threshold, points}...}: thresholds are damage in units of 10,000 (best guess; only the
    personal best uses it offline)."""
    best = 0
    for rule in lv.get('Score') or []:
        for step in rule[1:] if isinstance(rule, list) else []:
            if isinstance(step, list) and len(step) >= 2 and damage / 10000 >= step[0]:
                best = max(best, int(step[1]))
    return best

@rpc('VirCaptureTrial_LevelSettlement')
def trial_settlement(ctx, a):
    a = a or {}
    ctx.session.pop('vctrial', None)
    lv = next((r for r in gamedata.table('dlc/vircapture/trial') if r.get('ID') == int(a.get('nID') or 0)), None)
    score = trial_score(lv or {}, max(0, int(a.get('nTotalDamage') or 0)))
    if score > _get(ctx, S_TRIAL_POINTS):
        _set(ctx, S_TRIAL_POINTS, score)
    return {'nScore': score, 'tbAward': []}
