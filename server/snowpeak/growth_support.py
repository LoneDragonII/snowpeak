"""Logistics (support cards) growth and equipping. Client: Item/Logistics.lua; equip slots after MikuSB
(MIT, reference/MikuSB, SupporterCard_Equip): team 1 uses slots 1-3, team 2 slots 8-10, team 3 slots 11-13.
Talents (Enhance.Affixs = [id, level] x 3, then a pending reroll): talents 1 and 2 are rolled from the card's
AffixPool[1] and [2] when the card is obtained, talent 3 from AffixPool[3] once it reaches level 16 ("+15", client
Logistics.UnlockThirdAffix); fill_affixes adds whichever is missing (new cards, upgrades, and once at login)."""
from . import gamedata
from .handlers import rpc
from . import growth

FLAG_USE = 1
SLOT_TEAM = 7
TEAM_BASE = {1: 0, 2: 7, 3: 10}

def _support(ctx, iid):
    it = ctx.account.item(int(iid or 0))
    return it if it and growth.gdpl(it)[0] == 3 else None

def _row(it):
    return growth.template('item/templates/support_card', growth.gdpl(it)) or {}

def team_slot(card, kind, acc):
    team = acc.slot(card, SLOT_TEAM) or 1
    return kind + TEAM_BASE.get(team, 0)

@rpc('SupporterCard_Equip')
def equip(ctx, a):
    a = a or {}
    acc = ctx.account
    reply = 'Logistics_Equip' if a.get('Model') else 'Logistics_Change'
    ctx.reply_api = reply
    card, sup = acc.item(int(a.get('EqId') or 0)), _support(ctx, a.get('beEqId'))
    if not card or growth.gdpl(card)[0] != 1 or not sup:
        return {}
    kind = int(a.get('EqSlot') or growth.gdpl(sup)[1])
    slot = team_slot(card, kind, acc)
    holder = next((c for c in acc.p['Items'] if growth.gdpl(c)[0] == 1 and c is not card
                   and any(acc.slot(c, s) == sup['Id'] for s in (kind, kind + 7, kind + 10))), None)
    if holder and not a.get('bForce') and a.get('Model'):
        ctx.reply_api = 'Logistics_Confirm'
        return {}
    if holder:
        for s in (kind, kind + 7, kind + 10):
            if acc.slot(holder, s) == sup['Id']:
                acc.set_slot(holder, s, 0)
        ctx.sync.item(holder)
    old = acc.item(acc.slot(card, slot))
    acc.set_slot(card, slot, sup['Id'])
    if old and old is not sup and not any(acc.slot(c, s) == old['Id'] for c in acc.p['Items'] if growth.gdpl(c)[0] == 1 for s in range(1, 14)):
        old['Flag'] = int(old.get('Flag') or 0) & ~FLAG_USE; ctx.sync.item(old)
    sup['Flag'] = int(sup.get('Flag') or 0) | FLAG_USE
    ctx.sync.item(sup); ctx.sync.item(card); ctx.dirty = True
    return {}

@rpc('SupporterCard_Upgrade')
def upgrade(ctx, a):
    a = a or {}
    ctx.reply_api = 'Logistics_Upgrade'
    it = _support(ctx, a.get('Id'))
    if not it:
        return {}
    row = _row(it)
    cap = growth.level_limit(int(row.get('LevelLimitID') or 0), int(ctx.account.p.get('Level') or 1)) or 80
    got = growth.exp_from(ctx, a.get('tbMaterials'), (3,))
    if not got or not got[0] or any(m is it for m, _ in got[2]):
        return {}
    exp, cost, use = got
    if not growth.pay_silver(ctx, cost):
        return {}
    for m, n in use:
        growth.consume(ctx, m, n)
    growth.add_exp(ctx, it, 3, int(row.get('Color') or 3), exp, cap)
    fill_affixes(ctx, it)
    return {}

@rpc('SupporterCard_Break')
def support_break(ctx, a):
    a = a or {}
    ctx.reply_api = 'Logistics_Break'
    it = _support(ctx, a.get('Id'))
    if not it:
        return {}
    row = _row(it)
    br = next((r for r in gamedata.table('item/break') if r.get('ID') == row.get('BreakMatID')), {})
    b = int(growth.enh(it).get('Break') or 0)
    mats = br.get(f'Items{b + 1}')
    if not mats or not growth.has_all(ctx, mats):
        return {}
    growth.take_all(ctx, mats)
    growth.enh(it)['Break'] = b + 1
    ctx.sync.item(it); ctx.dirty = True
    return {}

AFFIX_MAIN, AFFIX_NEW = 3, 4

def _affix_value_rows():
    return {r['ID']: r for r in gamedata.table('item/support/affix') if r.get('ID')}

def _affix_levels(row):
    return next((v for k, v in row.items() if isinstance(v, list) and v and isinstance(v[0], list)), [])

def roll_affix(pool_id, exclude=()):
    import random
    pool = next((r for r in gamedata.table('item/support/affix_pool') if r.get('ID') == pool_id), None)
    if not pool:
        return None
    groups = [(pool.get(f'AffixGroup{i}'), int(pool.get(f'Weight{i}') or 0)) for i in range(1, 5) if pool.get(f'AffixGroup{i}')]
    if not groups:
        return None
    ids = random.choices([g for g, _ in groups], weights=[max(1, w) for _, w in groups])[0]
    ids = [i for i in ids if i not in exclude] or ids
    aid = random.choice(ids)
    levels = _affix_levels(_affix_value_rows().get(aid) or {})
    if not levels:
        return [aid, 1]
    lvl = random.choices(range(1, len(levels) + 1), weights=[max(1, int(l[1]) if len(l) > 1 else 1) for l in levels])[0]
    return [aid, lvl]

UNLOCK_THIRD = 16

def fill_affixes(ctx, it):
    """Roll the talents a logistics card should have but lacks. True if any was added."""
    if growth.gdpl(it)[0] != 3:
        return False
    pools = _row(it).get('AffixPool') or []
    af = _affixes(it)
    level = int(growth.enh(it).get('Level') or 1)
    added = False
    for n in range(min(len(pools), AFFIX_MAIN)):
        if af[2 * n] or (n == AFFIX_MAIN - 1 and level < UNLOCK_THIRD):
            continue
        new = roll_affix(int(pools[n]), {af[0], af[2], af[4]} - {0})
        if new:
            af[2 * n], af[2 * n + 1] = new
            added = True
    if added:
        _put_affixes(ctx, it, af)
    return added

def fill_all(ctx):
    return sum(fill_affixes(ctx, it) for it in list(ctx.account.p['Items']) if growth.gdpl(it)[0] == 3)

def _affixes(it):
    a = list(growth.enh(it).get('Affixs') or [])
    while len(a) < AFFIX_NEW * 2:
        a.append(0)
    return a

def _put_affixes(ctx, it, a):
    while a and not a[-1]:
        a.pop()
    growth.enh(it)['Affixs'] = a
    ctx.sync.item(it); ctx.dirty = True

@rpc('SupporterCard_ResetAffix')
def reset_affix(ctx, a):
    it = _support(ctx, (a or {}).get('Id'))
    row = _row(it) if it else {}
    pools, cost = row.get('AffixPool') or [], row.get('AffixCost')
    if not it or len(pools) < AFFIX_MAIN or it.get('Expiration'):
        return {}
    if cost and not growth.has_all(ctx, [cost]):
        return '"tip.not_material_for_break"'
    af = _affixes(it)
    new = roll_affix(int(pools[AFFIX_MAIN - 1]), {af[0], af[2]})
    if not new:
        return {}
    if cost:
        growth.take_all(ctx, [cost])
    af[(AFFIX_NEW - 1) * 2:(AFFIX_NEW - 1) * 2 + 2] = new
    _put_affixes(ctx, it, af)
    return {'Id': it['Id']}

@rpc('SupporterCard_SelectAffix')
def select_affix(ctx, a):
    a = a or {}
    it = _support(ctx, a.get('Id'))
    if not it:
        return {}
    af = _affixes(it)
    new = af[(AFFIX_NEW - 1) * 2:(AFFIX_NEW - 1) * 2 + 2]
    if a.get('SelectNew') and new[0] and new[1]:
        af[(AFFIX_MAIN - 1) * 2:(AFFIX_MAIN - 1) * 2 + 2] = new
    af[(AFFIX_NEW - 1) * 2:(AFFIX_NEW - 1) * 2 + 2] = [0, 0]
    _put_affixes(ctx, it, af)
    return {'Id': it['Id']}

AFFIX_PENDING, SLOT_AFFIX_INDEX, FIXED_GID, FIXED_SID = 5, 1, 150, 1

def _pending(af):
    while len(af) < AFFIX_PENDING * 2:
        af.append(0)
    return (AFFIX_PENDING - 1) * 2

def _initial(ctx, a, fixed):
    a = a or {}
    it = _support(ctx, a.get('Id'))
    idx = int(a.get('Index') or 0)
    row = _row(it) if it else {}
    pools = row.get('AffixPool') or []
    if not it or idx not in (1, 2) or len(pools) < idx or it.get('Expiration'):
        return {}
    locked = ctx.account.slot(it, SLOT_AFFIX_INDEX)
    if locked and locked != idx:
        return '"error.BadParam"'
    cost = [row.get('FixedAffixCost')] if fixed else list(row.get('InitialAffixCost') or [])
    cost = [c for c in cost if isinstance(c, list) and len(c) >= 5]
    if cost and not growth.has_all(ctx, cost):
        return '"tip.not_material_for_break"'
    af = _affixes(it)
    if fixed:
        aid = int(a.get('FixedId') or 0)
        levels = _affix_levels(_affix_value_rows().get(aid) or {})
        if not aid or aid in (af[0], af[2]):
            return '"error.BadParam"'
        import random
        new = [aid, random.choices(range(1, len(levels) + 1), weights=[max(1, int(l[1]) if len(l) > 1 else 1) for l in levels])[0] if levels else 1]
    else:
        new = roll_affix(int(pools[idx - 1]), {af[0], af[2]})
    if not new:
        return {}
    if cost:
        growth.take_all(ctx, cost)
    p = _pending(af)
    af[p:p + 2] = new
    if not locked:
        ctx.account.set_slot(it, SLOT_AFFIX_INDEX, idx)
    if not fixed:
        n = ctx.account.get_attr(FIXED_GID, FIXED_SID) + 1
        ctx.account.set_attr(FIXED_GID, FIXED_SID, n); ctx.sync.attr(FIXED_GID, FIXED_SID, n)
    _put_affixes(ctx, it, af)
    return {'Id': it['Id']}

@rpc('SupporterCard_ResetInitialAffix')
def reset_initial_affix(ctx, a):
    """One of the first two affixes rerolled from its own pool (item/templates/support_card AffixPool[index]) for
    InitialAffixCost; the result waits in affix 5 until chosen. The first reroll fixes which of the two (card slot 1),
    and every normal reroll counts towards the directed-reroll item (attribute 150/1, item/support/fixed Num)."""
    ctx.reply_api = 'SupporterCard_ResetAffix'
    return _initial(ctx, a, False)

@rpc('SupporterCard_FixedResetInitialAffix')
def fixed_reset_initial_affix(ctx, a):
    """Directed reroll: the chosen affix (FixedId) at a rolled level, for FixedAffixCost."""
    ctx.reply_api = 'SupporterCard_ResetAffix'
    return _initial(ctx, a, True)

@rpc('SupporterCard_SelectInitialAffix')
def select_initial_affix(ctx, a):
    ctx.reply_api = 'SupporterCard_SelectAffix'
    a = a or {}
    it = _support(ctx, a.get('Id'))
    idx = int(a.get('Index') or 0)
    if not it or idx not in (1, 2):
        return {}
    af = _affixes(it)
    p = _pending(af)
    if a.get('SelectNew') and af[p] and af[p + 1]:
        af[(idx - 1) * 2:(idx - 1) * 2 + 2] = af[p:p + 2]
    af[p:p + 2] = [0, 0]
    _put_affixes(ctx, it, af)
    return {'Id': it['Id']}

@rpc('SupporterCard_ReceiveFixedItem')
def receive_fixed_item(ctx, a):
    row = next((r for r in gamedata.table('item/support/fixed') if r.get('ID')), None)
    need = int((row or {}).get('Num') or 0)
    have = ctx.account.get_attr(FIXED_GID, FIXED_SID)
    item = (row or {}).get('Item') or []
    if not row or not need or have < need or len(item) < 5:
        return {}
    from . import rewards
    ctx.account.set_attr(FIXED_GID, FIXED_SID, have - need); ctx.sync.attr(FIXED_GID, FIXED_SID, have - need)
    rewards.grant(ctx, item[:4], item[4])
    ctx.dirty = True
    return {'tbRewards': item[:5]}
