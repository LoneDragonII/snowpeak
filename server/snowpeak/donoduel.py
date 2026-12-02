"""Dono Duel (event 35): the creature-catching mode. Client DLC/DonoDuel/*.lua.

Attribute group 185 (DonoDuel.lua): 1 season, 2 last creature id, 3 storeroom size, 4 leader skill, 5 rogue runs,
6 best arena kills, 10-13 / 14-17 / 18-23 rogue / arena / endless teams (two creature ids per word, high | low),
31-35 skills seen, 41-60 creatures seen, 91-92 skill tree (bits), 101-107 bag-in-use bits, and from 1001 one block of
10 words per creature (id 1..350): +0 template << 16 | star, +1 quality << 16 | flags (bit 0 locked, 1-3 skill locks),
+2..+4 attack / defense / health, +5 skill1 << 16 | skill2, +6 skill3 << 16.
Group 186 (DonoDuelTask.lua): per task (id >= 100) bit 0 accepted, bit 1 rewarded, bits 2+ progress.

Catches: a cleared catch room (DonoDuelRogue_RoomSettlement) rolls creatures from the room's hero pool
(dlc/DonoDuel/donoduel_catch_room_heropool: Number, BondWeight -> donoduel_herocard by BondID, StarWeight,
QualityWeight, Currency); the turntable minigame gives one. Upgrades cost nothing offline. Story tasks: accepting a
task whose objective the client doesn't report itself completes it, so the story can go on.
"""
import random
from . import gamedata, rewards
from .handlers import rpc
from .features import DONO_GID as GID

TASK_GID = 186
S_UNIQUE, S_LEADER, S_ROGUE, S_ARENA = 2, 4, 5, 6
TEAMS = {1: (10, 13), 2: (14, 17), 3: (18, 23)}
S_TREE, S_BAG, STEP, MAX_UNIQUE = 91, 1001, 10, 350

def _t(name):
    return gamedata.table('dlc/DonoDuel/' + name)

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    ctx.account.set_attr(GID, sid, int(v) & 0xffffffff); ctx.sync.attr(GID, sid, int(v) & 0xffffffff); ctx.dirty = True

def _base(uid):
    return S_BAG + (uid - 1) * STEP

def _weighted(pairs, rng):
    pairs = [(k, w) for k, w in pairs if w > 0]
    if not pairs:
        return None
    x = rng.random() * sum(w for _, w in pairs)
    for k, w in pairs:
        if x < w:
            return k
        x -= w
    return pairs[-1][0]

def new_creature(ctx, tmp_id, star=1, quality=0, rng=None):
    """Store a creature (template, star 1-5, quality 0-5) in the next free slot; returns its id or 0."""
    rng = rng or random.Random()
    card = next((r for r in _t('donoduel_herocard') if r.get('ID') == tmp_id), None)
    uid = _get(ctx, S_UNIQUE) + 1
    if not card or uid > MAX_UNIQUE:
        return 0
    b = _base(uid)
    def stat(key):
        tbl = {int(x[0]): int(x[1]) for x in card.get(key) or [] if isinstance(x, list) and len(x) > 1}
        return tbl.get(quality + 1) or int(card.get(key + 'Initial') or 0)
    skills = [int(s['SkillID']) for s in _t('donoduel_herocard_skill')]
    s1, s2, s3 = (rng.sample(skills, 3) if len(skills) >= 3 else [0, 0, 0])
    _set(ctx, b, tmp_id << 16 | star)
    _set(ctx, b + 1, quality << 16)
    _set(ctx, b + 2, stat('Attack')); _set(ctx, b + 3, stat('Defense')); _set(ctx, b + 4, stat('Health'))
    _set(ctx, b + 5, s1 << 16 | s2); _set(ctx, b + 6, s3 << 16)
    _set(ctx, S_UNIQUE, uid)
    seen = 41 + (tmp_id - 1) // 30                       # creature seen (collection)
    _set(ctx, seen, _get(ctx, seen) | 1 << ((tmp_id - 1) % 30))
    return uid

def roll(ctx, phase, count=None, rng=None):
    """Creatures from the hero pool of a catch phase. Returns (ids, currency rewards)."""
    rng = rng or random.Random()
    pools = [p for p in _t('donoduel_catch_room_heropool') if p.get('Phase') == phase] or _t('donoduel_catch_room_heropool')[:1]
    if not pools:
        return [], []
    pool = rng.choice(pools)
    cards = _t('donoduel_herocard')
    ids = []
    for _ in range(count or int(pool.get('Number') or 1)):
        bond = _weighted([(int(b[0]), int(b[1])) for b in pool.get('BondWeight') or []], rng)
        options = [c['ID'] for c in cards if bond in (c.get('BondID') or [])] or [c['ID'] for c in cards]
        star = (_weighted(list(enumerate(pool.get('StarWeight') or [1], 1)), rng) or 1)
        quality = (_weighted(list(enumerate(pool.get('QualityWeight') or [1])), rng) or 0)
        uid = new_creature(ctx, rng.choice(options), star, quality, rng)
        if uid:
            ids.append(uid)
    got = []
    cur = pool.get('Currency') or []
    if len(cur) >= 2:
        sid = int(cur[0]) * 2 + 1
        v = ctx.account.get_attr(rewards.CURRENCY_GROUP, sid) + int(cur[1])
        ctx.account.set_attr(rewards.CURRENCY_GROUP, sid, v); ctx.sync.attr(rewards.CURRENCY_GROUP, sid, v)
    return ids, got

# ---------- rogue runs (catching) ----------
@rpc('DonoDuelRogue_EnterLevel')
def rogue_enter(ctx, a):
    seed = random.randint(1, 99999)
    ctx.session['dono'] = {'level': int((a or {}).get('nID') or 0), 'seed': seed}
    return {'nSeed': seed}

@rpc('DonoDuelRogue_RoomSettlement')
def room_settlement(ctx, a):
    a = a or {}
    if a.get('bUnfinished'):
        return {}
    catch = next((c for c in _t('donoduel_catch_battle') if c.get('CatchID') == int(a.get('nCatchId') or 0)), {})
    ids, _ = roll(ctx, int(catch.get('Phase') or 1))
    return {'tbAward': {'tbHeroCard': ids}}

@rpc('DonoDuelRogue_MiniGameSettlement')
def minigame(ctx, a):
    ids, _ = roll(ctx, 1, count=1)
    return {'nUniqueId': ids[0] if ids else 0}

@rpc('DonoDuelRogue_LevelSettlement')
def rogue_settlement(ctx, a):
    _set(ctx, S_ROGUE, _get(ctx, S_ROGUE) + 1)
    ctx.session.pop('dono', None)
    from . import quests
    quests.event(ctx, 14)
    return {'tbAward': []}

@rpc('DonoDuelRogue_SelectBondTag')
def select_bond(ctx, a):
    return {'nBondTag': (a or {}).get('nBondTag')}

# ---------- arena ----------
@rpc('DonoDuelArena_EnterLevel')
def arena_enter(ctx, a):
    return {'nSeed': random.randint(1, 99999)}

@rpc('DonoDuelArena_LevelSettlement')
def arena_settlement(ctx, a):
    kills = int((a or {}).get('nKillNum') or (a or {}).get('nKill') or 0)
    if kills > _get(ctx, S_ARENA):
        _set(ctx, S_ARENA, kills)
    from . import quests
    quests.event(ctx, 14)
    return {'tbAward': []}

@rpc('DonoDuelArena_LevelFail')
def arena_fail(ctx, a):
    return {}

# ---------- creatures ----------
@rpc('DonoDuel_ChangeFormation')
def change_formation(ctx, a):
    a = a or {}
    lo, hi = TEAMS.get(int(a.get('nType') or 1), TEAMS[1])
    ids = [int(x) for x in a.get('tbFormation') or []][: (hi - lo + 1) * 2]
    for i, sid in enumerate(range(lo, hi + 1)):
        first = ids[2 * i] if 2 * i < len(ids) else 0
        second = ids[2 * i + 1] if 2 * i + 1 < len(ids) else 0
        _set(ctx, sid, first << 16 | second)
    return {'nType': a.get('nType'), 'bNotRefresh': a.get('bNotRefresh')}

def _flags(ctx, uid, bit, on):
    b = _base(uid) + 1
    v = _get(ctx, b)
    _set(ctx, b, v | 1 << bit if on else v & ~(1 << bit))

@rpc('DonoDuel_SetLock')
def set_lock(ctx, a):
    a = a or {}
    _flags(ctx, int(a.get('nUniqueId') or 0), 0, bool(a.get('bLock')))
    return {'nUniqueId': a.get('nUniqueId')}

@rpc('DonoDuel_LockSkill')
def lock_skill(ctx, a):
    a = a or {}
    _flags(ctx, int(a.get('nUniqueId') or 0), int(a.get('nLockSkillPos') or 1), bool(a.get('bLock')))
    return {'nUniqueId': a.get('nUniqueId')}

def _clear(ctx, uid):
    for k in range(STEP):
        if _get(ctx, _base(uid) + k):
            _set(ctx, _base(uid) + k, 0)

@rpc('DonoDuel_Recycle')
def recycle(ctx, a):
    for uid in (a or {}).get('tbRecycle') or []:
        _clear(ctx, int(uid))
    return {}

@rpc('DonoDuel_UpgradeStar')
def upgrade_star(ctx, a):
    a = a or {}
    uid = int(a.get('nUniqueId') or 0)
    for m in a.get('tbMaterial') or []:
        if int(m) != uid:
            _clear(ctx, int(m))
    v = _get(ctx, _base(uid))
    _set(ctx, _base(uid), (v & 0xffff0000) | min(5, (v & 0xffff) + 1))
    return {'nUniqueId': uid}

@rpc('DonoDuel_UpgradeQuality')
def upgrade_quality(ctx, a):
    uid = int((a or {}).get('nUniqueId') or 0)
    v = _get(ctx, _base(uid) + 1)
    _set(ctx, _base(uid) + 1, min(5, (v >> 16) + 1) << 16 | (v & 0xffff))
    return {'nUniqueId': uid}

@rpc('DonoDuel_UpgradeAttr')
def upgrade_attr(ctx, a):
    a = a or {}
    uid, pos = int(a.get('nUniqueId') or 0), max(1, min(3, int(a.get('nPos') or 1)))
    sid = _base(uid) + 1 + pos
    _set(ctx, sid, int(_get(ctx, sid) * 1.1) + 1)
    return {'nUniqueId': uid, 'nPos': pos}

@rpc('DonoDuel_UpgradeSkill')
def upgrade_skill(ctx, a):
    a = a or {}
    uid, pos, skill = int(a.get('nUniqueId') or 0), int(a.get('nPos') or 0), int(a.get('nSkillId') or 0)
    if 1 <= pos <= 3 and skill:
        sid, hi = (_base(uid) + 5, True) if pos == 1 else (_base(uid) + 5, False) if pos == 2 else (_base(uid) + 6, True)
        v = _get(ctx, sid)
        _set(ctx, sid, (skill << 16 | (v & 0xffff)) if hi else ((v & 0xffff0000) | skill))
    return {'nUniqueId': uid, 'nPos': pos, 'nSkillId': skill}

@rpc('DonoDuel_UpgradeLeaderSkill')
def upgrade_leader(ctx, a):
    _set(ctx, S_LEADER, int((a or {}).get('nSkillId') or 0))
    return {'nSkillId': (a or {}).get('nSkillId')}

@rpc('DonoDuel_StudySkillTree')
def study_tree(ctx, a):
    n = int((a or {}).get('nSkillId') or 0)
    if n > 0:
        sid = S_TREE + (n - 1) // 30
        _set(ctx, sid, _get(ctx, sid) | 1 << ((n - 1) % 30))
    return {'nSkillId': n}

# ---------- story tasks (group 186: bit 0 accepted, bit 1 rewarded, progress << 2) ----------
def _task(tid):
    return next((r for r in _t('donoduel_story_task') if r.get('ID') == tid), None)

def _tv(ctx, tid):
    return ctx.account.get_attr(TASK_GID, tid)

def _tset(ctx, tid, v):
    ctx.account.set_attr(TASK_GID, tid, v); ctx.sync.attr(TASK_GID, tid, v); ctx.dirty = True

@rpc('DonoDuelTask_Accept')
def task_accept(ctx, a):
    tid = int((a or {}).get('nId') or 0)
    t = _task(tid)
    if not t:
        return {'sError': 'error.BadParam'}
    v = _tv(ctx, tid) | 1
    if int(t.get('Objectives') or 0) != 10:            # objectives the client doesn't report: done on accept
        v = (v & 3) | int(t.get('CheckValue') or 1) << 2
    _tset(ctx, tid, v)
    return {'nId': tid}

@rpc('DonoDuelTask_DoSomething')
def task_do(ctx, a):
    tid = int((a or {}).get('nCheckTaskId') or 0)
    t = _task(tid)
    if t:
        _tset(ctx, tid, (_tv(ctx, tid) & 3) | int(t.get('CheckValue') or 1) << 2)
    return {'nId': tid}

def _task_reward(ctx, tid):
    t = _task(tid)
    v = _tv(ctx, tid)
    if not t or v & 2 or (v >> 2) < int(t.get('CheckValue') or 1):
        return None
    got = []
    for x in t.get('Reward1') or []:
        if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4]):
            got.append(x[:5])
    for x in t.get('Reward3') or []:                     # creatures: [template, star, quality]
        if isinstance(x, list) and x:
            new_creature(ctx, int(x[0]), int(x[1]) if len(x) > 1 else 1, int(x[2]) if len(x) > 2 else 0)
    _tset(ctx, tid, v | 2)
    return got

@rpc('DonoDuelTask_GetReward')
def task_reward(ctx, a):
    tid = int((a or {}).get('nId') or 0)
    got = _task_reward(ctx, tid)
    return {'nId': tid, 'tbReward': got or []} if got is not None else {'sError': 'achievement.NotFinished'}

@rpc('DonoDuelTask_QuickGetReward')
def task_quick(ctx, a):
    out = []
    for tid in (a or {}).get('tbIdList') or []:
        got = _task_reward(ctx, int(tid))
        if got:
            out.append(got)
    return {'tbRewards': out}
