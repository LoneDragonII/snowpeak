"""Rogue3D drone (DLC/Rogue3D/Rogue3DUav.lua, dlc/rogue3d/uav): attribute group 124: 3101 drone (uav ID), 3102 core,
3103 next free part index, 3104 parts held, 3105 + index a part = part ID (6 bits) | buff ID << 6 (12 bits) |
value << 18 (10 bits) | slot << 28 (4 bits, 0 = not fitted; a part type has the sum of its ComponentColumn counts as slots).
Buff battles drop parts for every wave reached (materialbuffdrop ComponentReward [count, [part types], [[quality,
weight], ...]]); a part's buff is drawn from its BuffGroupId (uav_buff Weight) with a value in ValueRange. The first
part also gives the drone and its first core. Merging four parts of one quality gives one part a quality higher
(the top quality stays)."""
import random
from . import gamedata
from .handlers import rpc

GID = 124
UAV, CORE, FREE, COUNT, PART, LAST = 3101, 3102, 3103, 3104, 3105, 3365
MAX_PARTS = 200

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    v = int(v) & 0xffffffff
    if _get(ctx, sid) != v:
        ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v); ctx.dirty = True

def _t(name):
    return gamedata.table(f'dlc/rogue3d/uav/{name}')

def unpack(v):
    return {'part': v & 0x3f, 'buff': v >> 6 & 0xfff, 'value': v >> 18 & 0x3ff, 'slot': v >> 28 & 0xf}

def pack(p):
    return p['part'] & 0x3f | (p['buff'] & 0xfff) << 6 | (p['value'] & 0x3ff) << 18 | (p['slot'] & 0xf) << 28

def parts(ctx):
    return {i: unpack(_get(ctx, PART + i)) for i in range(MAX_PARTS) if _get(ctx, PART + i)}

def _part_row(pid):
    return next((r for r in _t('uav_part') if r.get('ID') == pid), None)

def _recount(ctx):
    have = parts(ctx)
    _set(ctx, COUNT, len(have))
    _set(ctx, FREE, next((i for i in range(MAX_PARTS) if i not in have), MAX_PARTS))

def make_part(ctx, ptype, quality):
    rows = [r for r in _t('uav_part') if r.get('Type') == ptype and r.get('Quality') == quality]
    have = parts(ctx)
    idx = next((i for i in range(MAX_PARTS) if i not in have), None)
    if not rows or idx is None:
        return None
    row = random.choice(rows)
    buffs = [b for b in _t('uav_buff') if b.get('GroupId') == row.get('BuffGroupId')]
    b = random.choices(buffs, weights=[max(1, int(x.get('Weight') or 0)) for x in buffs])[0] if buffs else {}
    rng = next(iter((b.get('ValueRange') or {}).values()), [0, 0])
    value = random.randint(int(rng[0]), int(rng[-1])) if rng else 0
    _set(ctx, PART + idx, pack({'part': row['ID'], 'buff': int(b.get('ID') or 0), 'value': min(value, 0x3ff), 'slot': 0}))
    if not _get(ctx, UAV):
        u = (_t('uav') or [{}])[0]
        _set(ctx, UAV, int(u.get('ID') or 1)); _set(ctx, CORE, int((u.get('CoreList') or [1])[0]))
    _recount(ctx)
    return idx

def wave_drops(ctx, battle, waves):
    got = []
    for d in gamedata.table('dlc/rogue3d/score_model/materialbuffdrop'):
        cr = d.get('ComponentReward')
        if d.get('MaterialBuffBattleID') != battle or int(d.get('Waves') or 0) > waves or not cr or len(cr) < 3:
            continue
        for _ in range(int(cr[0])):
            q = random.choices([x[0] for x in cr[2]], weights=[max(0, int(x[1])) for x in cr[2]])[0] if any(x[1] for x in cr[2]) else 1
            idx = make_part(ctx, int(random.choice(cr[1])), int(q))
            if idx is not None:
                got.append(idx)
    return got

def _slots(ctx, ptype):
    u = next((r for r in _t('uav') if r.get('ID') == _get(ctx, UAV)), {})
    return sum(int(c[2]) for c in u.get('ComponentColumn') or [] if len(c) > 2 and int(c[1]) == ptype)

@rpc('Rogue3DUav_Equip')
def equip(ctx, a):
    a = a or {}
    idx, slot, rep = int(a.get('nIdx') or 0), int(a.get('nSlotIdx') or 0), a.get('nReplaceIdx')
    have = parts(ctx)
    p = have.get(idx)
    row = _part_row(p['part']) if p else None
    if not row or slot > _slots(ctx, int(row['Type'])):
        return {'sErrTip': 'rogue3.massage_UavErrorTips7'}
    if slot:
        for j, q in have.items():
            r = _part_row(q['part']) or {}
            if j != idx and q['slot'] == slot and r.get('Type') == row['Type']:
                q['slot'] = 0
                _set(ctx, PART + j, pack(q))
    if rep is not None and int(rep) in have and int(rep) != idx:
        q = have[int(rep)]
        q['slot'] = 0
        _set(ctx, PART + int(rep), pack(q))
    p['slot'] = slot
    _set(ctx, PART + idx, pack(p))
    return {'nIdx': idx, 'nSlotIdx': slot, 'nReplaceIdx': rep}

@rpc('Rogue3DUav_Merge')
def merge(ctx, a):
    ids = [int(x) for x in a] if isinstance(a, list) else []
    have = parts(ctx)
    if len(ids) != 4 or len(set(ids)) != 4 or any(i not in have or have[i]['slot'] for i in ids):
        return {'sErrTip': 'rogue3.massage_UavErrorTips3'}
    quals = {int((_part_row(have[i]['part']) or {}).get('Quality') or 0) for i in ids}
    if len(quals) != 1:
        return {'sErrTip': 'rogue3.massage_UavPartComposeQualityDiscrepancy'}
    q = quals.pop()
    top = max(int(r.get('Quality') or 0) for r in _t('uav_part'))
    types = [int((_part_row(have[i]['part']) or {}).get('Type') or 1) for i in ids]
    for i in ids:
        _set(ctx, PART + i, 0)
    _recount(ctx)
    idx = make_part(ctx, random.choice(types), min(top, q + 1))
    return {'nIdx': idx}

@rpc('Rogue3DUav_ChangeCore')
def change_core(ctx, a):
    cid = int((a or {}).get('nCoreId') or 0)
    u = next((r for r in _t('uav') if r.get('ID') == _get(ctx, UAV)), {})
    if cid not in (u.get('CoreList') or []):
        return {'sErrTip': 'rogue3.massage_UavErrorTips5'}
    _set(ctx, CORE, cid)
    return {'nCoreId': cid}
