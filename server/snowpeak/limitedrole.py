"""Limited-time character for new accounts (client Activity/LimitedRole.lua, activity Class limited_role 556,
item/card/limited_time; the beginner guide's CheckLimited*Get steps and the activity page call these).

An account created on or after a row's registrationTime gets that row's character (with its default weapon and
outfit), weapon (weapon[1]) and support cards (support_card) as limited items: Item.Expiration > 0 marks them on the
client. Offline they last condition_get[2] days (3650) from the grant, and LimitedTime_CheckLimitedItemUpdate does not
shorten them. Activity DIY data (attribute group 50, activity * 10 + pos + 2): 1 taken, 2 recycled (never offline).
Replies: the granted items as [[g, d, p, l, n], ...] (client LimitedRole.LimitedItemGet). Owned items are not given
twice; a real (non-limited) copy counts as owned.
"""
from . import clock, gamedata
from .handlers import rpc

DAY = 86400
D_TAKEN = 1

def _rows():
    return gamedata.table('item/card/limited_time')

def _conf(ctx, gdpl=None):
    created = int(ctx.account.p.get('CreateTime') or 0)
    now = clock.now()
    for r in _rows():
        g = [r.get('Genre'), r.get('Detail'), r.get('Particular'), r.get('Level')]
        start, end = clock.parse(r.get('registrationTime')), clock.parse(r.get('EndTime'))
        if gdpl and [int(x) for x in gdpl[:4]] != g:
            continue
        if created >= start and start <= now < end:
            return r
    return None

def _days(r):
    cond = r.get('condition_get') or []
    return int(cond[1]) if len(cond) > 1 and str(cond[1]).isdigit() else 3650

def _owned(acc, g):
    from .account import pack_gdpl
    t = pack_gdpl(*g[:4])
    return next((it for it in acc.p['Items'] if it['Template'] == t), None)

def _mark(ctx, it, r):
    it['Expiration'] = clock.now() + _days(r) * DAY
    ctx.sync.item(it); ctx.dirty = True

def _taken(ctx, r):
    aid = int(r.get('ActivityID') or 0)
    if aid:
        sid = aid * 10 + D_TAKEN + 2
        if ctx.account.get_attr(50, sid) != 1:
            ctx.account.set_attr(50, sid, 1); ctx.sync.attr(50, sid, 1); ctx.dirty = True

def _arg_gdpl(a):
    a = a or {}
    g = a.get('tbGDPL') if isinstance(a, dict) else a
    if isinstance(g, dict):
        g = g.get('tbGDPL') or [g.get('g'), g.get('d'), g.get('p'), g.get('l')]
    return [int(x) for x in g[:4]] if isinstance(g, list) and len(g) >= 4 and all(x is not None for x in g[:4]) else None

@rpc('LimitedTime_CheckLimitedRoleGet')
def role_get(ctx, a):
    r = _conf(ctx, _arg_gdpl(a))
    if not r:
        return []
    g = [r['Genre'], r['Detail'], r['Particular'], r['Level']]
    if _owned(ctx.account, g):
        return []
    from . import gacha
    gacha.give_character(ctx, g)
    card = _owned(ctx.account, g)
    _mark(ctx, card, r)
    w = ctx.account.item(int((card.get('Slots') or {}).get('4') or 0))
    if w:
        _mark(ctx, w, r)
    _taken(ctx, r)
    return [g + [1]]

@rpc('LimitedTime_CheckLimitedWeaponGet')
def weapon_get(ctx, a):
    r = _conf(ctx)
    w = (r or {}).get('weapon') or []
    if not w or not isinstance(w[0], list) or _owned(ctx.account, w[0]):
        return []
    g = [int(x) for x in w[0][:4]]
    it = ctx.account.add_item(*g, count=1, enhance={'Level': 1})
    _mark(ctx, it, r)
    return [g + [1]]

@rpc('LimitedTime_CheckLimitedSupportGet')
def support_get(ctx, a):
    r = _conf(ctx)
    out = []
    for s in (r or {}).get('support_card') or []:
        g = [int(x) for x in s[:4]]
        if _owned(ctx.account, g):
            continue
        it = ctx.account.add_item(*g, count=1, enhance={'Level': 1})
        _mark(ctx, it, r)
        out.append(g + [1])
    return out

@rpc('LimitedTime_CheckLimitedItemUpdate')
def item_update(ctx, a):
    return {}

@rpc('LimitedTime_CheckLimitedItemRecycle')
def item_recycle(ctx, a):
    return {}
