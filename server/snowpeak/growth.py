"""Character growth: levels, breakthroughs, pro levels, nerves (spine), flags, unlocking with fragments.
Formats follow the client (UMG/Role/RoleCard.lua, Item/RoleBreak.lua, Item/Spine.lua, Item/Item.lua) and MikuSB
(MIT, reference/MikuSB, GameServer/Server/CallGS/Handlers/Girl).
Missions counted: operative upgrades (type 21), nerve nodes channelled (50 first count, 103)."""
import json
from . import gamedata, rewards
from .handlers import rpc

SILVER_SID = 7
CARD_MAX = 80
FLAG_LEAVE, FLAG_LIKE = 8, 64
SLOT_SUPPORTER_INDEX = 7
SPINE_GID = 30
T_CARD_UPGRADE, T_NERVE_FIRST, T_NERVE = 21, 50, 103
MAX_MAST, MAX_SUB = 6, 9
EXCLUSIVE = {(5, 9, 2, 2): 0, (5, 9, 2, 3): 1}

def consume(ctx, it, n):
    from .items import consume as use
    use(ctx, it, n)

def gdpl(it):
    t = int(it['Template'])
    return (t & 0xffff, t >> 16 & 0xffff, t >> 32 & 0xffff, t >> 48 & 0xffff)

def template(table, g):
    return next((r for r in gamedata.table(table) if (r['Genre'], r['Detail'], r['Particular'], r['Level']) == tuple(g[:4])), None)

def enh(it):
    return it.setdefault('Enhance', {})

def count_of(ctx, g):
    return sum(int(i.get('Count', 0)) for i in ctx.account.p['Items'] if gdpl(i) == tuple(g[:4]))

def has_all(ctx, mats):
    need = {}
    for m in mats or []:
        if isinstance(m, list) and len(m) >= 5:
            need[tuple(m[:4])] = need.get(tuple(m[:4]), 0) + int(m[4])
    return all(count_of(ctx, g) >= n for g, n in need.items())

def take_all(ctx, mats):
    for m in mats or []:
        if not (isinstance(m, list) and len(m) >= 5):
            continue
        left = int(m[4])
        for it in [i for i in ctx.account.p['Items'] if gdpl(i) == tuple(m[:4])]:
            n = min(left, int(it.get('Count', 0)))
            if n:
                consume(ctx, it, n); left -= n
            if not left:
                break

def silver(ctx):
    return ctx.account.get_attr(rewards.CURRENCY_GROUP, SILVER_SID)

def pay_silver(ctx, n):
    if silver(ctx) < n:
        return False
    v = silver(ctx) - n
    ctx.account.set_attr(rewards.CURRENCY_GROUP, SILVER_SID, v); ctx.sync.attr(rewards.CURRENCY_GROUP, SILVER_SID, v)
    return True

def need_exp(genre, color, lvl):
    row = next((r for r in gamedata.table('item/upgrade_exp') if r.get('Lv') == lvl), {})
    col = {1: 'CardNeedExp', 2: 'WeaponNeedExp', 3: 'SusNeedExp'}[genre]
    return int(row.get(('SSR' + col) if color == 5 else col) or 0)

def level_limit(limit_id, account_level, kind=1):
    row = next((r for r in gamedata.table('item/level_limit') if r.get('ID') == limit_id and r.get('Type') == kind), None)
    if not row:
        return None
    near_a, near_l = 0, 0
    for a, l in row.get('Limit') or []:
        if a < account_level:
            near_a, near_l = a, l
        elif a == account_level:
            return l
        else:
            return int(near_l + (l - near_l) * (account_level - near_a) / (a - near_a))
    return near_l

def add_exp(ctx, it, genre, color, exp, cap):
    e = enh(it)
    lvl, cur = max(1, int(e.get('Level') or 1)), int(e.get('Exp') or 0) + exp
    while lvl < cap:
        need = need_exp(genre, color, lvl)
        if need <= 0 or cur < need:
            break
        cur -= need; lvl += 1
    e['Level'], e['Exp'] = lvl, cur
    ctx.sync.item(it); ctx.dirty = True

def exp_from(ctx, mats, expected_genres):
    """Exp and silver cost of {Id, Num} materials (supplies ProvideExp/ConsumeGold, or weapons/logistics used up)."""
    exp = cost = 0
    use = []
    for m in mats or []:
        it = ctx.account.item(int(m.get('Id') or 0)) if isinstance(m, dict) else None
        n = int(m.get('Num') or 1) if isinstance(m, dict) else 0
        if not it or n <= 0 or int(it.get('Count', 0)) < n or int(it.get('Flag') or 0) & 3:
            return None
        g = gdpl(it)
        row = template('item/templates/suplies', g) if g[0] == 5 else template({2: 'item/templates/weapon', 3: 'item/templates/support_card'}.get(g[0], 'item/templates/suplies'), g)
        if not row or not int(row.get('ProvideExp') or 0) or (g[0] != 5 and g[0] not in expected_genres):
            return None
        exp += int(row['ProvideExp']) * n
        cost += abs(int(row.get('ConsumeGold') or 0)) * n
        use.append((it, n))
    return exp, cost, use

def _card(ctx, iid):
    it = ctx.account.item(int(iid or 0))
    return it if it and gdpl(it)[0] == 1 else None

@rpc('GirlCard_UpdateLevel')
def card_level(ctx, a):
    a = a or {}
    it = _card(ctx, a.get('Id'))
    if not it:
        return {'sErr': 'error.BadParam'}
    row = template('item/templates/card', gdpl(it)) or {}
    cap = min(CARD_MAX, level_limit(int(row.get('LevelLimitID') or 0), int(ctx.account.p.get('Level') or 1)) or CARD_MAX)
    got = exp_from(ctx, a.get('tbMaterials'), ())
    if not got or not got[0]:
        return {'sErr': 'tip.material_not_enough'}
    exp, cost, use = got
    if not pay_silver(ctx, cost):
        return {'sErr': 'tip.material_not_enough'}
    for m, n in use:
        consume(ctx, m, n)
    add_exp(ctx, it, 1, int(row.get('Color') or 4), exp, cap)
    from . import quests
    quests.event(ctx, T_CARD_UPGRADE)
    return None

def break_list(mat_id):
    row = next((r for r in gamedata.table('item/cardbreak/break') if r.get('ID') == mat_id), None)
    if row:
        out = []
        for i in range(1, 10):
            for j in range(1, 20):
                if f'{i}Items{j}' in row:
                    out.append(row[f'{i}Items{j}'])
        return out
    row = next((r for r in gamedata.table('item/cardbreak/breaknew') if r.get('ID') == mat_id), None)
    return [row[f'{i}Items1'] for i in range(1, 5) if f'{i}Items1' in row] if row else []

def _card_break(ctx, it):
    row = template('item/templates/card', gdpl(it)) or {}
    steps = break_list(int(row.get('BreakMatID') or 0))
    b = int(enh(it).get('Break') or 0)
    if b >= len(steps):
        return 'tip.girlcard_break_max'
    if not has_all(ctx, steps[b]):
        return 'tip.not_material_for_break'
    take_all(ctx, steps[b])
    enh(it)['Break'] = b + 1
    ctx.sync.item(it); ctx.dirty = True
    return None

@rpc('GirlCard_UpByBreak')
def card_break(ctx, a):
    a = a or {}
    it = _card(ctx, a.get('pId'))
    if not it or int(a.get('nBreakLv') or 0) != int(enh(it).get('Break') or 0) + 1:
        return {'sErr': 'error.BadParam'}
    err = _card_break(ctx, it)
    return {'sErr': err} if err else {}

@rpc('GirlCard_UpBySpecialBreak')
def card_special_break(ctx, a):
    it = _card(ctx, (a or {}).get('nCardId'))
    if not it:
        return {'sErr': 'error.BadParam'}
    err = _card_break(ctx, it)
    return {'sErr': err} if err else {}

@rpc('GirlCard_UpdateBreak')
def card_update_break(ctx, a):
    it = _card(ctx, (a or {}).get('Id'))
    if it:
        _card_break(ctx, it)
    return None

def prolevel_row(g):
    return next((r for r in gamedata.table('item/card/prolevel') if tuple(r.get('GDPL') or ()) == tuple(g[:4])), None)

def _cond_ok(ctx, it, cond):
    for c in cond or []:
        if c and c[0] == 6 and int(enh(it).get('Level') or 1) < int(c[-1]):
            return False
        if c and c[0] == 7 and int(enh(it).get('Break') or 0) < int(c[-1]):
            return False
    return True

@rpc('GirlCard_ProLevelPromote')
def pro_level(ctx, a):
    it = _card(ctx, (a or {}).get('nID'))
    if not it:
        return {'sErr': 'error.BadParam'}
    row = prolevel_row(gdpl(it)) or {}
    nxt = int(enh(it).get('ProLevel') or 0) + 1
    if nxt > 3 or not _cond_ok(ctx, it, row.get(f'Condition{nxt}')):
        return {'sErr': 'error.condition_limit'}
    enh(it)['ProLevel'] = nxt
    ctx.sync.item(it); ctx.dirty = True
    return {}

def spine_data(ctx, d):
    try:
        v = json.loads(ctx.account.get_str_attr(SPINE_GID, d) or '{}')
    except ValueError:
        v = {}
    if isinstance(v, list):
        v = {str(i + 1): x for i, x in enumerate(v) if isinstance(x, dict)}
    return v if isinstance(v, dict) else {}

def save_spine(ctx, d, data):
    keys = sorted(int(k) for k in data)
    if keys and keys == list(range(1, len(keys) + 1)):
        s = json.dumps([data[str(k)] for k in keys], separators=(',', ':'))
    else:
        s = json.dumps(data, separators=(',', ':'))
    ctx.account.set_str_attr(SPINE_GID, d, s); ctx.sync.str_attr(SPINE_GID, d, s); ctx.dirty = True

def _entry(data, p):
    e = data.setdefault(str(p), {})
    e.setdefault('ns', 0); e.setdefault('tbn', [0, 0])
    return e

@rpc('GirlCard_ReceiveProLevelAward')
def pro_award(ctx, a):
    a = a or {}
    it = _card(ctx, a.get('nID'))
    if not it:
        return {'tbAward': []}
    g = gdpl(it)
    row, data = prolevel_row(g) or {}, spine_data(ctx, g[1])
    e = _entry(data, g[2])
    tbr = (e.get('tbr') or [0, 0, 0]) + [0, 0, 0]
    tbr = tbr[:3]
    levels = [int(a['nProLevel'])] if a.get('nProLevel') else [1, 2, 3]
    got = []
    for lv in levels:
        if 1 <= lv <= int(enh(it).get('ProLevel') or 0) and not tbr[lv - 1]:
            tbr[lv - 1] = 1
            got += [x[:5] for x in row.get(f'Award{lv}') or [] if rewards.grant(ctx, x[:4], x[4])]
    e['tbr'] = tbr
    save_spine(ctx, g[1], data)
    return {'tbAward': got}

def spines(it):
    s = list(enh(it).get('Spines') or [])
    while len(s) < MAX_MAST:
        s.append(0)
    return s

def _spine_cost(it, sub):
    g = gdpl(it)
    card = template('item/templates/card', g) or {}
    sp = next((r for r in gamedata.table('item/skill/spine') if r.get('ID') == card.get('SpineID')), {})
    prog = min(1 + sum(1 for m in spines(it) if m >> (MAX_SUB - 1) & 1), MAX_MAST)
    nc = next((r for r in gamedata.table('item/skill/nodecondition') if r.get('ID') == sp.get(f'Node{prog}Req')), {})
    return nc.get(f'Node{sub}Cost') or [], nc.get(f'Node{sub}Refund') or [], nc.get(f'Node{sub}Condition') or []

def _pay_spine(ctx, it, cost):
    g = gdpl(it)
    data = spine_data(ctx, g[1]); e = _entry(data, g[2])
    tbn = (list(e.get('tbn') or []) + [0, 0])[:2]
    need = []
    for m in cost:
        idx = EXCLUSIVE.get(tuple(m[:4]))
        n = int(m[4])
        if idx is not None:
            use = min(n, tbn[idx]); tbn[idx] -= use; n -= use
        if n:
            need.append(list(m[:4]) + [n])
    if not has_all(ctx, need):
        return False
    take_all(ctx, need)
    e['tbn'] = tbn
    save_spine(ctx, g[1], data)
    return True

def _unlock_node(ctx, it, mast, sub):
    s = spines(it)
    if not (1 <= mast <= MAX_MAST and 1 <= sub <= MAX_SUB) or s[mast - 1] >> (sub - 1) & 1:
        return 'tip.girlcard_alread_break'
    cost, _, cond = _spine_cost(it, sub)
    if cond and isinstance(cond[0], list) and int(enh(it).get('Level') or 1) < int(cond[0][1]):
        return 'tip.lv_lower'
    if not _pay_spine(ctx, it, cost):
        return 'tip.not_material'
    s[mast - 1] |= 1 << (sub - 1)
    enh(it)['Spines'] = s
    g = gdpl(it)
    data = spine_data(ctx, g[1]); _entry(data, g[2])['ns'] = mast
    save_spine(ctx, g[1], data)
    ctx.sync.item(it); ctx.dirty = True
    from . import quests
    quests.event(ctx, T_NERVE_FIRST); quests.event(ctx, T_NERVE)
    return None

@rpc('GirlSpine_MasterUnlock')
def spine_master(ctx, a):
    a = a or {}
    it = _card(ctx, a.get('pId'))
    if it:
        g = gdpl(it)
        data = spine_data(ctx, g[1]); _entry(data, g[2])['ns'] = int(a.get('NodeId') or 0)
        save_spine(ctx, g[1], data)
    return None

@rpc('GirlSpine_ChildUnLock')
def spine_child(ctx, a):
    a = a or {}
    it = _card(ctx, a.get('pId'))
    info = a.get('tbInfo') or {}
    if not it:
        return {'sErr': 'error.BadParam'}
    mast, sub = int(info.get('Indx') or 0), int(info.get('InSubIdx') or 0)
    err = _unlock_node(ctx, it, mast, sub)
    if err:
        return {'sErr': err}
    return {'tb': {'D': gdpl(it)[1], 'pId': it['Id'], 'MastIdx': mast, 'SubIdx': sub}}

@rpc('GirlSpine_UnlockNodeOneKey')
def spine_one_key(ctx, a):
    a = a or {}
    it = _card(ctx, a.get('pId'))
    ctx.reply_api = 'GirlSpine_ChildUnLock'
    if not it:
        return {'sErr': 'error.BadParam'}
    mast, last, err = int(a.get('nIdx') or 0), 0, None
    for sub in sorted(int(x) for x in a.get('tbOneKey') or []):
        if spines(it)[max(0, mast - 1)] >> (sub - 1) & 1:
            continue
        err = _unlock_node(ctx, it, mast, sub)
        if err:
            break
        last = sub
    if not last:
        return {'sErr': err or 'tip.not_material'}
    return {'tb': {'D': gdpl(it)[1], 'pId': it['Id'], 'MastIdx': mast, 'SubIdx': last}}

@rpc('GirlSpine_ChildNodeReset')
def spine_reset(ctx, a):
    """Every unlocked node back; their refunds (nodecondition NodeRefund) go to the character's own stash (tbn)."""
    it = _card(ctx, (a or {}).get('pId'))
    if not it:
        return {}
    g = gdpl(it)
    data = spine_data(ctx, g[1]); e = _entry(data, g[2])
    tbn = (list(e.get('tbn') or []) + [0, 0])[:2]
    shown = {}
    s = spines(it)
    for m in range(MAX_MAST):
        for sub in range(1, MAX_SUB + 1):
            if s[m] >> (sub - 1) & 1:
                for r in _spine_cost(it, sub)[1]:
                    idx = EXCLUSIVE.get(tuple(r[:4]))
                    if idx is not None:
                        tbn[idx] += int(r[4])
                    else:
                        rewards.grant(ctx, r[:4], r[4])
                    shown[tuple(r[:4])] = shown.get(tuple(r[:4]), 0) + int(r[4])
    enh(it)['Spines'] = [0] * MAX_MAST
    e['tbn'], e['ns'] = tbn, 0
    save_spine(ctx, g[1], data)
    ctx.sync.item(it); ctx.dirty = True
    return {'D': g[1], 'tbItem': [list(k) + [v] for k, v in shown.items()]}

def _flag(ctx, it, bit, on):
    f = int(it.get('Flag') or 0)
    it['Flag'] = f | bit if on else f & ~bit
    ctx.sync.item(it); ctx.dirty = True

@rpc('GirlCard_SetRoleLeave')
def role_leave(ctx, a):
    a = a or {}
    for i in a.get('tbID') or []:
        it = _card(ctx, i)
        if it:
            _flag(ctx, it, FLAG_LEAVE, int(a.get('nValue') or 0) == 1)
    return {}

@rpc('GirlCard_SetRoleLikeFlag')
def role_like(ctx, a):
    a = a or {}
    it = _card(ctx, a.get('nCardID'))
    if not it:
        return {'sErr': 'error.BadParam'}
    _flag(ctx, it, FLAG_LIKE, int(a.get('nFlag') or 0) == 1)
    return {}

@rpc('RoleCard_SetSupporterTeamIndex')
def supporter_index(ctx, a):
    a = a or {}
    it = _card(ctx, a.get('Id'))
    if it:
        ctx.account.set_slot(it, SLOT_SUPPORTER_INDEX, int(a.get('Index') or 0))
        ctx.sync.item(it); ctx.dirty = True
    return None

@rpc('GirlCard_UnLockCharacter')
def unlock_character(ctx, a):
    """A character from her fragments (card Pieces)."""
    a = a or {}
    g = tuple(int(a.get(k) or 0) for k in ('g', 'd', 'p', 'l'))
    row = template('item/templates/card', g)
    if not row or any(gdpl(i) == g for i in ctx.account.p['Items']):
        return None
    pieces = row.get('Pieces') or []
    if not has_all(ctx, pieces):
        return None
    take_all(ctx, pieces)
    from . import gacha
    gacha.give_character(ctx, g)
    return None
