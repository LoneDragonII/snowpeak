"""Weapon growth: levels (break_level_limit caps), breakthroughs (item/break, account-level gate), evolution
(item/weapon/skill_upgrade), one-key to max, parts and part display, the max-level part reward (attribute 112).
Client: Item/Weapon.lua, UMG/Arms/*. Weapon upgrades count missions of type 38."""
from . import gamedata, rewards
from .handlers import rpc
from . import growth

PART_GID = 112
T_WEAPON_UPGRADE = 38
FLAG_USE, FLAG_LOCK, FLAG_DEFAULT_PART, FLAG_DEFAULT_AUDIO = 1, 2, 16, 32

def _weapon(ctx, iid):
    it = ctx.account.item(int(iid or 0))
    return it if it and growth.gdpl(it)[0] == 2 else None

def _row(it):
    return growth.template('item/templates/weapon', growth.gdpl(it)) or {}

def break_caps(row):
    lim = next((r for r in gamedata.table('item/break_level_limit') if r.get('ID') == row.get('BreakLimitID')), {})
    return [int(lim[f'Break{i}']) for i in range(10) if f'Break{i}' in lim]

def level_cap(it):
    caps = break_caps(_row(it))
    b = int(growth.enh(it).get('Break') or 0)
    return caps[b] if b < len(caps) else (caps[-1] if caps else int(growth.enh(it).get('Level') or 1))

def max_break_for_account(row, account_level):
    lim = next((r for r in gamedata.table('item/level_limit') if r.get('ID') == row.get('LevelLimitID') and r.get('Type') == 2), None)
    if not lim:
        return 99
    best = 0
    for a, b in lim.get('Limit') or []:
        if a <= account_level:
            best = b
    return best

def _break_mats(row, step):
    br = next((r for r in gamedata.table('item/break') if r.get('ID') == row.get('BreakMatID')), {})
    return br.get(f'Items{step}')

def _mark_max_part(ctx, it):
    row = _row(it)
    part = row.get('WeaponPartsAward')
    caps = break_caps(row)
    if part and caps and int(growth.enh(it).get('Level') or 1) >= caps[-1]:
        idx = int(f'{part[1]}{part[2]}')
        if not ctx.account.get_attr(PART_GID, idx) & 1:
            v = ctx.account.get_attr(PART_GID, idx) | 1
            ctx.account.set_attr(PART_GID, idx, v); ctx.sync.attr(PART_GID, idx, v)

def _mats(pairs):
    out = []
    for p in pairs or []:
        if isinstance(p, list) and len(p) >= 2:
            out.append({'Id': p[0], 'Num': p[1]})
        elif isinstance(p, dict):
            out.append(p)
    return out

def _level_up(ctx, it, pairs):
    got = growth.exp_from(ctx, _mats(pairs), (2,))
    if not got or not got[0] or any(m is it for m, _ in got[2]):
        return 'tip.material_not_enough'
    exp, cost, use = got
    if not growth.pay_silver(ctx, cost):
        return 'tip.material_not_enough'
    for m, n in use:
        growth.consume(ctx, m, n)
    growth.add_exp(ctx, it, 2, int(_row(it).get('Color') or 3), exp, level_cap(it))
    _mark_max_part(ctx, it)
    return None

def _break(ctx, it):
    row = _row(it)
    b = int(growth.enh(it).get('Break') or 0)
    if b >= len(break_caps(row)) - 1:
        return 'tip.girlcard_break_max'
    if b >= max_break_for_account(row, int(ctx.account.p.get('Level') or 1)):
        return 'tip.break_condition_inconformity'
    mats = _break_mats(row, b + 1) or []
    cost = sum(abs(int((growth.template('item/templates/suplies', m) or {}).get('ConsumeGold') or 0)) * int(m[4]) for m in mats)
    if not growth.has_all(ctx, mats) or growth.silver(ctx) < cost:
        return 'tip.not_material_for_break'
    growth.take_all(ctx, mats); growth.pay_silver(ctx, cost)
    growth.enh(it)['Break'] = b + 1
    ctx.sync.item(it); ctx.dirty = True
    return None

@rpc('Weapon_Upgrade')
def upgrade(ctx, a):
    a = a or {}
    it = _weapon(ctx, a.get('Id'))
    if not it:
        return {'sErr': 'error.BadParam'}
    err = _level_up(ctx, it, a.get('tbMat'))
    if not err:
        from . import quests
        quests.event(ctx, T_WEAPON_UPGRADE)
    return {'sErr': err} if err else {'bMaxUnLock': int(growth.enh(it).get('Level') or 1) >= level_cap(it)}

@rpc('Weapon_Break')
def weapon_break(ctx, a):
    it = _weapon(ctx, (a or {}).get('Id'))
    err = _break(ctx, it) if it else 'error.BadParam'
    return f'"{err}"' if err else None

@rpc('Weapon_OneKeyToMax')
def one_key(ctx, a):
    """{nBreak, [[item, count]...], 1 = break afterwards} steps in order."""
    a = a or {}
    it = _weapon(ctx, a.get('Id'))
    if not it:
        return {'sErr': 'error.BadParam'}
    for step in sorted(a.get('tbBreakUpgradeMat') or [], key=lambda s: s[0] if isinstance(s, list) and s else 0):
        if not isinstance(step, list) or len(step) < 2:
            continue
        if step[1]:
            err = _level_up(ctx, it, step[1])
            if err:
                return {'sErr': err}
        if len(step) > 2 and step[2] and int(growth.enh(it).get('Level') or 1) >= level_cap(it):
            if _break(ctx, it):
                break
    return {'bMaxUnLock': int(growth.enh(it).get('Level') or 1) >= level_cap(it)}

@rpc('Weapon_Evolution')
def evolution(ctx, a):
    a = a or {}
    it, mat = _weapon(ctx, a.get('Id')), ctx.account.item(int(a.get('nItemId') or 0))
    if not it or not mat or mat is it:
        return '"error.BadParam"'
    row = _row(it)
    steps = next((r for r in gamedata.table('item/weapon/skill_upgrade') if r.get('ID') == row.get('EvolutionMatID')), {})
    ev = int(growth.enh(it).get('Evolue') or 0)
    need = steps.get(f'Items{ev + 1}')
    if not need:
        return '"tip.not_material"'
    ok = False
    for m in need:
        if len(m) == 1 and growth.gdpl(mat) == growth.gdpl(it):
            ok = True
        elif len(m) >= 4 and growth.gdpl(mat) == tuple(m[:4]):
            ok = True
    if not ok or int(mat.get('Flag') or 0) & (FLAG_USE | FLAG_LOCK):
        return '"tip.not_material"'
    if not growth.pay_silver(ctx, int(row.get('EvolutionGold') or 0)):
        return '"tip.not_material"'
    growth.consume(ctx, mat, 1)
    growth.enh(it)['Evolue'] = ev + 1
    ctx.sync.item(it); ctx.dirty = True
    return None

def _flag(ctx, it, bit, on):
    it['Flag'] = int(it.get('Flag') or 0) | bit if on else int(it.get('Flag') or 0) & ~bit
    ctx.sync.item(it); ctx.dirty = True

@rpc('Weapon_ShowDefaultPart')
def show_default(ctx, a):
    a = a or {}
    it = _weapon(ctx, a.get('Id'))
    if it:
        _flag(ctx, it, FLAG_DEFAULT_PART, int(a.get('nFlag') or 0) == 1)
    return None

@rpc('Weapon_SetDefaultAudio')
def default_audio(ctx, a):
    a = a or {}
    it = _weapon(ctx, a.get('Id'))
    if it:
        _flag(ctx, it, FLAG_DEFAULT_AUDIO, int(a.get('nFlag') or 0) == 1)
    return None

@rpc('Weapon_SetAssignShowDefaultPart')
def assign_default(ctx, a):
    a = a or {}
    it = _weapon(ctx, a.get('Id'))
    if it:
        aff = list(growth.enh(it).get('Affixs') or [])
        while len(aff) < 2:
            aff.append(0)
        t = int(a.get('nType') or 0)
        aff[1] = aff[1] | 1 << t if int(a.get('nFlag') or 0) == 1 else aff[1] & ~(1 << t)
        growth.enh(it)['Affixs'] = aff
        ctx.sync.item(it); ctx.dirty = True
    return None

@rpc('Weapon_ReplacePart')
def replace_part(ctx, a):
    a = a or {}
    it = _weapon(ctx, a.get('Id'))
    slot, pid = int(a.get('Type') or 0), int(a.get('PartId') or 0)
    if not it or slot <= 0:
        return '"error.BadParam"'
    part = ctx.account.item(pid) if pid else None
    if pid and (not part or growth.gdpl(part)[0] != 6):
        return '"error.BadParam"'
    old = ctx.account.item(ctx.account.slot(it, slot))
    if old and old is not part:
        _flag(ctx, old, FLAG_USE, False)
    if part:
        for w in ctx.account.p['Items']:
            if w is not it and growth.gdpl(w)[0] == 2 and ctx.account.slot(w, slot) == pid:
                ctx.account.set_slot(w, slot, 0); ctx.sync.item(w)
        _flag(ctx, part, FLAG_USE, True)
    ctx.account.set_slot(it, slot, pid)
    ctx.sync.item(it); ctx.dirty = True
    return None

@rpc('Weapon_GetUpgradePartUnlock')
def part_award(ctx, a):
    a = a or {}
    g = a.get('gdpl') or []
    if len(g) < 4:
        return '"error.BadParam"'
    idx = int(f'{g[1]}{g[2]}')
    v = ctx.account.get_attr(PART_GID, idx)
    if not v & 1 or v >> 5 & 1:
        return '"error.BadParam"'
    rewards.grant(ctx, g[:4], 1)
    ctx.account.set_attr(PART_GID, idx, v | 1 << 5); ctx.sync.attr(PART_GID, idx, v | 1 << 5); ctx.dirty = True
    return None
