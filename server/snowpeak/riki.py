"""Archive (riki/Riki.txt, client riki/riki.lua): attribute group 103, entry id N -> sid (N // 1000 - 1) * 30 +
ceil(N % 1000 / 30), bit N % 30 = obtained; sid + 500 same bit = new-entry red dot. Item entries (characters, weapons,
logistics, outfits, parts, gifts) unlock when the item is created (Account.add_item), monster entries when a stage
settlement lists the monster (tbMonster), story fragments through RikiLogic_AddExploreRiki, souvenirs through
RikiLogic_AddSouvenirRiki. For CG entries the bit means "used as a loading picture" (RikiLogic_SetCGRikiLoading).
Before 0.1.4 the server put an entry at bit N % 30 instead of (N % 1000) % 30 (same sid), so most entries it unlocked
showed as not obtained and others showed in their place. repair() moves those bits once per save (marker RikiBits):
bits the official account already had (the export saved by Save My Account) stay, every bit the server added is moved
to its entry's real place; a save with no official record keeps its bits and only gets the owned items' entries."""
import glob, os
from . import gamedata, pb
from .handlers import rpc

GID, RED = 103, 500
MARKER, FIXED, FIRST_LOCAL = 'RikiBits', 2, 800000001
ITEM_TYPES, MONSTER, EXPLORE = (1, 2, 3, 5, 8, 13), 4, 7
_maps = {}

def _build():
    from .account import pack_gdpl
    items, monsters, explore, ids = {}, {}, {}, set()
    for r in gamedata.table('riki/Riki'):
        c, t = r.get('Condition'), r.get('Type')
        if r.get('Id'):
            ids.add(int(r['Id']))
        if not c or not r.get('Id'):
            continue
        if t in ITEM_TYPES:
            for g in (c if isinstance(c[0], list) else [c]):
                if isinstance(g, list) and len(g) >= 4:
                    items.setdefault(pack_gdpl(*g[:4]), r['Id'])
        elif t == MONSTER:
            for m in c:
                monsters.setdefault(int(m), r['Id'])
        elif t == EXPLORE and len(c) > 1:
            explore.setdefault(int(c[1]), r['Id'])
    _maps.update(items=items, monsters=monsters, explore=explore, ids=ids)

def maps():
    if not _maps:
        _build()
    return _maps

def place(rid):
    rid = int(rid)
    return (rid // 1000 - 1) * 30 + -(-(rid % 1000) // 30), rid % 1000 % 30

def _old_rid(sid, bit):
    kind, row = (sid - 1) // 30 + 1, (sid - 1) % 30
    for n in range(row * 30 + 1, row * 30 + 31):
        if (kind * 1000 + n) % 30 == bit:
            return kind * 1000 + n
    return 0

def _official(acc):
    pid = acc.p.get('Pid')
    if not pid:
        return None
    if int(pid) >= FIRST_LOCAL:
        return {}
    exp = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(acc.path))), 'export')
    for f in sorted(glob.glob(os.path.join(exp, f'login_*_{pid}.bin')), reverse=True):
        try:
            attrs = pb.decode(open(f, 'rb').read(), pb.RSP_LOGIN)['Data'].get('Attrs') or {}
        except Exception:
            continue
        return {int(k) & 0xffff: int(v) for k, v in attrs.items() if int(k) >> 16 == GID}
    return None

def repair(acc):
    if acc.p.get(MARKER) == FIXED:
        return 0
    base, ids, moved = _official(acc), maps()['ids'], 0
    if base is not None:
        for sid in range(1, RED):
            cur = acc.get_attr(GID, sid)
            if not cur and not base.get(sid):
                continue
            keep, extra = base.get(sid, 0), cur & ~base.get(sid, 0)
            for bit in range(30):
                if extra >> bit & 1:
                    rid = _old_rid(sid, bit)
                    if rid in ids:
                        keep |= 1 << place(rid)[1]; moved += 1
                    else:
                        keep |= 1 << bit
            red = acc.get_attr(GID, sid + RED) & base.get(sid + RED, 0)
            if keep != cur:
                acc.set_attr(GID, sid, keep)
            if red != acc.get_attr(GID, sid + RED):
                acc.set_attr(GID, sid + RED, red)
    m = maps()['items']
    for it in acc.p.get('Items') or []:
        rid = m.get(it.get('Template'))
        if rid and not has(acc, rid):
            set_bit(acc, rid, True, False)
    acc.attr_changes.clear()
    acc.p[MARKER] = FIXED
    return moved or 1

def has(acc, rid):
    sid, bit = place(rid)
    return acc.get_attr(GID, sid) >> bit & 1

def set_bit(acc, rid, on=True, red=True):
    sid, bit = place(rid)
    if sid <= 0:
        return
    keys = [sid] + ([sid + RED] if red else [])
    for s in keys:
        v = acc.get_attr(GID, s)
        nv = v | 1 << bit if on else v & ~(1 << bit)
        if nv != v:
            acc.set_attr(GID, s, nv)
            acc.attr_changes.append((GID, s))

def unlock(acc, rid):
    if rid and not has(acc, rid):
        set_bit(acc, rid)

def on_item(acc, template):
    unlock(acc, maps()['items'].get(template))

def backfill(acc):
    m = maps()['items']
    for it in acc.p.get('Items') or []:
        unlock(acc, m.get(it.get('Template')))
    n = len(acc.attr_changes)
    acc.attr_changes.clear()
    return n

def on_monsters(acc, ids):
    m = maps()['monsters']
    for i in ids or []:
        try:
            unlock(acc, m.get(int(i)))
        except (TypeError, ValueError):
            pass

def flush(ctx):
    acc = ctx.account
    for gid, sid in acc.attr_changes:
        ctx.sync.attr(gid, sid, acc.get_attr(gid, sid))
    if acc.attr_changes:
        ctx.dirty = True
    acc.attr_changes.clear()

@rpc('RikiLogic_AddExploreRiki')
def add_explore(ctx, a):
    fid = a if isinstance(a, int) else int((a or {}).get('nId') or 0) if isinstance(a, dict) else int(a or 0)
    unlock(ctx.account, maps()['explore'].get(fid))
    ctx.reply_api = False
    return None

@rpc('RikiLogic_AddSouvenirRiki')
def add_souvenir(ctx, a):
    rid = a if isinstance(a, int) else int(a or 0) if not isinstance(a, dict) else 0
    if rid in maps()['ids']:
        unlock(ctx.account, rid)
    ctx.reply_api = False
    return None

@rpc('RikiLogic_SetCGRikiLoading')
def set_cg_loading(ctx, a):
    a = a or {}
    for rid in a.get('tbID1') or []:
        set_bit(ctx.account, int(rid), True, False)
    for rid in a.get('tbID2') or []:
        set_bit(ctx.account, int(rid), False, False)
    return {}
