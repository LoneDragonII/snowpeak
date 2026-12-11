"""Granting items/currencies, stamina (vigor) and player experience.

Reward tuples sent to the client are [G, D, P, L, count, category] where category 1 = first clear,
2 = base drop, 3 = random drop (matches the captured official settlement replies).
Monthly card: the card item (LuaType monthcard_box, Param1 days) adds its days to the card's end time, attribute
group 26 sid 0 (IBLogic.BuyGroupId / nMonthCardTask); monthcard_active / monthcard_daily serve the daily sign-in.
Currency ids (attribute group 1, sid = type*2+1) follow MikuSB's AttrIds (MIT): money 1, gold 2, silver 3.
"""
import time
from . import clock, gamedata
from .account import pack_gdpl

CURRENCY_GROUP = 1
CUR_SID = {'gold_box': 5, 'silver_box': 7, 'sevenDay_Box1': 11}   # Gold (Gold), Silver (Silver), Seven Days points (cash 5): attribute group 1
# Premium (money_box, money type 1) is NOT an attribute: see Account.premium() / add_premium() below
STACKABLE_GENRES = {4, 5}
VIGOR_SECONDS = 360   # 1 stamina per 6 minutes (client LocalNotification.lua)

def vigor_tick(ctx):
    """Regeneration while playing: the client does not count stamina up itself, it shows what the server sends
    (core 2 vigor, core 4 last regeneration time; the refill timer counts from that time). Called every half minute
    per connection (gameserver.py); queues a sync when the value or the time moved."""
    p = ctx.account.p
    before = (int(p.get('Vigor', 0)), int(p.get('LastVigorTime', 0)))
    v = vigor(ctx)
    if (v, int(p.get('LastVigorTime', 0))) != before:
        ctx.sync.core['2'] = v; ctx.sync.core['4'] = int(p['LastVigorTime']); ctx.dirty = True
        return True
    return False

MONTHCARD_GROUP = 26
MONTHCARD_ITEM = (4, 3, 4, 1)
MONTHCARD_GIFTS = ((4, 3, 2, 1), (4, 2, 1, 6), (5, 28, 1, 1, 1))

def monthcard_active(ctx):
    return ctx.account.get_attr(MONTHCARD_GROUP, 0) > clock.now()

def monthcard_daily(ctx):
    o = others(MONTHCARD_ITEM) or {}
    out = []
    for g, n in zip(MONTHCARD_GIFTS, (o.get('Param2'), o.get('Param3'), MONTHCARD_GIFTS[2][4])):
        if int(n or 0) > 0 and grant(ctx, g[:4], int(n)):
            out.append(list(g[:4]) + [int(n)])
    return out

def others(g):
    return gamedata.by_id_gdpl('item/templates/others').get(tuple(g))

def skin_extras(g):
    """Items that come with an outfit (card_skin row): its interactive 3D mode / lobby wallpaper (ManifestationId,
    genre 19), its weapon skin (WeaponSkinID, genre 17) and profile items ("profile", genres 9 and 12). The official
    server granted these together with the outfit (they are in every officially bought outfit's save)."""
    r = gamedata.by_id_gdpl('item/templates/card_skin').get(tuple(g)) or {}
    out = [tuple(r[k][:4]) for k in ('ManifestationId', 'WeaponSkinID') if r.get(k)]
    return out + [tuple(p[:4]) for p in r.get('profile') or []]

def grant_skin_extras(ctx, g):
    """Grant whatever of skin_extras(g) the account doesn't own yet. Returns the granted list."""
    got = []
    for e in skin_extras(g):
        if not ctx.account.find_stack(*e):
            grant(ctx, e, 1); got.append(e)
    return got

def grant(ctx, g, count):
    """Give count of item g=(G,D,P,L). Returns True when something was granted. Missions of Type 3 ("obtain N of
    item Param") count it (quests.item_event)."""
    done = _grant(ctx, g, count)
    if done:
        from . import quests
        quests.item_event(ctx, quests.T_ITEM_GAIN, g, count)
    return done

def _grant(ctx, g, count):
    acc = ctx.account
    g = tuple(int(x) for x in g[:4]); count = int(count)
    if count <= 0:
        return False
    if g[0] == 4:
        o = others(g)
        lt = (o or {}).get('LuaType')
        if lt == 'money_box':
            add_premium(ctx, count * int(o.get('Param1') or 1)); return True
        if lt in CUR_SID:
            sid = CUR_SID[lt]
            val = acc.get_attr(CURRENCY_GROUP, sid) + count * int(o.get('Param1') or 1)
            acc.set_attr(CURRENCY_GROUP, sid, val); ctx.sync.attr(CURRENCY_GROUP, sid, val)
            return True
        if lt == 'cashbox':                                     # event coins: Param2 each of cash Param1 (attribute 1/cash*2+1)
            sid = int(o.get('Param1') or 0) * 2 + 1
            if sid > 1:
                val = acc.get_attr(CURRENCY_GROUP, sid) + count * int(o.get('Param2') or 1)
                acc.set_attr(CURRENCY_GROUP, sid, val); ctx.sync.attr(CURRENCY_GROUP, sid, val)
                return True
        if lt == 'monthcard_box':
            end = max(acc.get_attr(MONTHCARD_GROUP, 0), clock.now()) + count * int(o.get('Param1') or 30) * 86400
            acc.set_attr(MONTHCARD_GROUP, 0, end); ctx.sync.attr(MONTHCARD_GROUP, 0, end)
            return True
        if lt == 'explore_exp_box':
            from . import darkzone
            darkzone.add_exp(ctx, count * int(o.get('Param1') or 1)); return True
        if lt == 'vircapture_exp_box':                          # VirCapture capture exp (vircapture.py)
            from . import vircapture
            vircapture.add_exp(ctx, count * int(o.get('Param1') or 1)); return True
        if lt == 'rogue3d_exp_box':
            from . import rogue3d
            rogue3d.add_exp(ctx, count * int(o.get('Param1') or 1)); return True
        if lt == 'rmolexp':
            from . import rmol
            rmol.add_exp(ctx, count * int(o.get('Param1') or 1)); return True
        if lt == 'fishexp_box':                                 # fishing exp (fishing.py)
            from . import fishing
            fishing.add_exp(ctx, count * int(o.get('Param1') or 1)); return True
        if lt == 'playerexp_box':
            add_player_exp(ctx, count * int(o.get('Param1') or 1)); return True
        if lt == 'bppoint_box':                                 # battle pass exp
            from . import battlepass
            battlepass.add_exp(ctx, count * int(o.get('Param1') or 1)); return True
    if g[0] in STACKABLE_GENRES:
        it = acc.find_stack(*g)
        if it:
            it['Count'] = int(it.get('Count', 0)) + count
        else:
            it = acc.add_item(*g, count=count)
        ctx.sync.item(it)
        return True
    if g[0] == 1:
        from . import gacha
        for _ in range(count):
            gacha.give_character(ctx, g)
        return True
    if g[0] == 18:
        from . import vircapture
        made = [vircapture.new_creature(ctx, g) for _ in range(count)]
        if all(made):
            return True
        count -= sum(1 for m in made if m)
    for _ in range(count):
        enh = {'Level': 1} if g[0] in (1, 2, 3) else None
        it = acc.add_item(*g, count=1, enhance=enh)
        if g[0] == 3:
            from . import growth_support
            growth_support.fill_affixes(ctx, it)
        ctx.sync.item(it)
    if g[0] == 7:
        grant_skin_extras(ctx, g)
    return True

def take(ctx, g, count):
    """Remove count of a stackable item or currency; False if not enough. Missions of Type 5 ("use N of item
    Param") count it."""
    done = _take(ctx, g, count)
    if done:
        from . import quests
        quests.item_event(ctx, quests.T_ITEM_USE, g, count)
    return done

def _take(ctx, g, count):
    acc = ctx.account
    g = tuple(int(x) for x in g[:4])
    if g[0] == 4:
        o = others(g); lt = (o or {}).get('LuaType')
        if lt == 'money_box':
            return spend_premium(ctx, count)
        if lt in CUR_SID:
            sid = CUR_SID[lt]; have = acc.get_attr(CURRENCY_GROUP, sid)
            if have < count:
                return False
            acc.set_attr(CURRENCY_GROUP, sid, have - count); ctx.sync.attr(CURRENCY_GROUP, sid, have - count)
            return True
        sid = int(o.get('Param1') or 0) * 2 + 1 if lt == 'cashbox' else 0
        need = count * int(o.get('Param2') or 1) if sid > 1 else 0
        if sid > 1 and acc.get_attr(CURRENCY_GROUP, sid) >= need:
            have = acc.get_attr(CURRENCY_GROUP, sid)
            acc.set_attr(CURRENCY_GROUP, sid, have - need); ctx.sync.attr(CURRENCY_GROUP, sid, have - need)
            return True
    it = acc.find_stack(*g)
    if not it or int(it.get('Count', 0)) < count:
        return False
    it['Count'] = int(it['Count']) - count
    ctx.sync.item(it)
    return True

# ---------- stamina ----------
def max_vigor(ctx):
    lv = gamedata.by_id('player/levels', 'Level').get(int(ctx.account.p.get('Level', 1)), {})
    return int(lv.get('MaxVigor') or 240)

def vigor(ctx):
    """Current stamina including regeneration since LastVigorTime."""
    p = ctx.account.p
    now = clock.now(); v = int(p.get('Vigor', 0)); mx = max_vigor(ctx)
    last = int(p.get('LastVigorTime', now))
    if last > now:                                      # the clock moved back (another event selected)
        p['LastVigorTime'] = last = now
    if v < mx:
        n = (now - last) // VIGOR_SECONDS
        if n > 0:
            v = min(mx, v + n)
            p['LastVigorTime'] = last + n * VIGOR_SECONDS if v < mx else now
            p['Vigor'] = v
    return v

def set_vigor(ctx, v):
    p = ctx.account.p
    was_full = int(p.get('Vigor', 0)) >= max_vigor(ctx)
    p['Vigor'] = max(0, int(v))
    if was_full and p['Vigor'] < max_vigor(ctx):
        p['LastVigorTime'] = clock.now()
    ctx.sync.core['2'] = p['Vigor']; ctx.sync.core['4'] = int(p.get('LastVigorTime') or clock.now())

def spend_vigor(ctx, n):
    v = vigor(ctx)
    if v < n:
        return False
    set_vigor(ctx, v - n)
    if n > 0:
        from . import quests
        quests.event(ctx, 4, n)
        from . import puzzle
        puzzle.on_vigor(ctx, n)                                # puzzle keys
    return True

# ---------- player exp ----------
def add_player_exp(ctx, n):
    """The level goes to the client (core 0) only when it changes: the client opens its level-up screen for every level
    it receives, so a sync of the same level after a sweep showed "level up" at the top level."""
    p = ctx.account.p
    lvl, exp = int(p.get('Level', 1)), int(p.get('Exp', 0)) + int(n)
    levels = gamedata.by_id('player/levels', 'Level')
    while True:
        row = levels.get(lvl, {}); need = row.get('MaxExp')
        if not isinstance(need, int) or exp < need or lvl + 1 not in levels:
            break
        exp -= need; lvl += 1
        for gift in levels.get(lvl, {}).get('GiftItems', []) or []:
            grant(ctx, gift[:4], gift[4])
    if not isinstance(levels.get(lvl, {}).get('MaxExp'), int):
        exp = 0  # max level
    old = int(p.get('Level', 1))
    p['Level'], p['Exp'] = lvl, exp
    if lvl != old:
        ctx.sync.core['0'] = lvl
    ctx.sync.core['1'] = exp
    from . import quests
    quests.state(ctx, 1, lvl)                                   # "reach adjutant level N"

def roll_and_grant(ctx, drop_ids, category, rng):
    """Roll each drop id, grant the items, return reward tuples for the client."""
    out = []
    for did in drop_ids or []:
        for g, n in gamedata.roll_drop(did, rng):
            if grant(ctx, g, n):
                out.append([*g, n, category])
    return out

# ---------- premium currency (Money / Premium) earned by playing ----------
MONEY_ITEM = (4, 9, 1, 3)     # Premium, LuaType money_box, Param1 = 1; its icon is the Premium one (cash table ID 1)
GOLD_ITEM = (4, 3, 2, 1)  # Gold, LuaType gold_box, Param1 = 1 (cash table ID 2)

def add_premium(ctx, n):
    acc = ctx.account
    v = acc.premium() + int(n)
    acc.set_premium(v); ctx.sync.money[acc.money_key()] = v
    return v

def spend_premium(ctx, n):
    acc = ctx.account
    if acc.premium() < int(n):
        return False
    add_premium(ctx, -int(n))
    return True

def give_gold(ctx, n, category):
    """Grant n Gold and return a reward tuple for the client's award list (or None)."""
    n = int(n)
    if n <= 0:
        return None
    grant(ctx, GOLD_ITEM, n)
    return [*GOLD_ITEM, n, category]

def give_money(ctx, n, category):
    """Grant n Money and return a reward tuple for the client's award list (or None)."""
    n = int(n)
    if n <= 0:
        return None
    grant(ctx, MONEY_ITEM, n)
    return [*MONEY_ITEM, n, category]
