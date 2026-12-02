"""Profile page (Setting/PlayerSetting.lua, Friend/Profile.lua): Player.ShowItems (item ids, 1-based index: 1-3 and
7-8 showcase characters, 4 lobby character, 5 avatar, 6 avatar frame, 9-13 showcase outfits, 14-16 badges, 17 cover,
18 name card, 19 chat bubble) and Player.ShowAttrs (22 birthday month, 23 day, 24 birthday shown = 2).
Changes are sent back as the whole lists in NtfSyncPlayer. The birthday letter (Activity/BirthdayMail.lua, riki/wishmail
by year) is marked read in attribute 155 [year]."""
from .handlers import rpc

CARDS, SKINS, BADGES = (1, 2, 3, 7, 8), (9, 10, 11, 12, 13), (14, 15, 16)
GIRL, FACE, FRAME, COVER, NAMECARD, BUBBLE = 4, 5, 6, 17, 18, 19
B_MONTH, B_DAY, B_SHOW = 22, 23, 24

def _list(ctx, key, size):
    v = ctx.account.p.setdefault(key, [])
    while len(v) < size:
        v.append(0)
    return v

def set_items(ctx, pairs):
    v = _list(ctx, 'ShowItems', 20)
    for i, iid in pairs:
        v[i - 1] = max(0, int(iid or 0))
    ctx.sync.show_items = v
    ctx.dirty = True

def set_attrs(ctx, pairs):
    v = _list(ctx, 'ShowAttrs', 30)
    for i, n in pairs:
        v[i - 1] = max(0, int(n or 0))
    ctx.sync.show_attrs = v
    ctx.dirty = True

def _owned(ctx, iid):
    return iid in (0, -1) or ctx.account.item(iid) is not None

@rpc('PlayerSetting_ChangeShowCard')
def show_card(ctx, a):
    iid = int((a or {}).get('nID') or 0)
    if _owned(ctx, iid):
        set_items(ctx, [(GIRL, iid)])
    return None

@rpc('PlayerSetting_ChangeAccountShowCard')
def account_card(ctx, a):
    a = a or {}
    i, iid = int(a.get('nIndex') or 0), int(a.get('nItemID') or 0)
    if not 1 <= i <= len(CARDS) or not _owned(ctx, iid):
        return '"tip.BadParam"'
    set_items(ctx, [(CARDS[i - 1], iid)])
    return None

@rpc('PlayerSetting_ChangeAccountShowSkin')
def account_skin(ctx, a):
    a = a or {}
    i, iid = int(a.get('nIndex') or 0), int(a.get('nItemID') or 0)
    if not 1 <= i <= len(SKINS) or not _owned(ctx, iid):
        return '"tip.BadParam"'
    set_items(ctx, [(SKINS[i - 1], iid)])
    return None

@rpc('PlayerSetting_SetProfileFace')
def face(ctx, a):
    a = a or {}
    head, frame = int(a.get('nHeadItemID') or 0), int(a.get('nFrameItemID') or 0)
    if not head or not _owned(ctx, head) or not _owned(ctx, frame):
        return '"tip.InvaildHead"'
    set_items(ctx, [(FACE, head), (FRAME, frame)])
    return None

@rpc('PlayerSetting_SetShowBadge')
def badges(ctx, a):
    ids = [int(x or 0) for x in ((a or {}).get('tbBadge') or [])][:3]
    if not all(_owned(ctx, x) for x in ids):
        return '"tip.BadParam"'
    set_items(ctx, [(BADGES[i], x) for i, x in enumerate(ids)])
    return None

def _one(ctx, a, idx):
    iid = int((a or {}).get('nID') or 0)
    if not _owned(ctx, iid):
        return '"tip.BadParam"'
    set_items(ctx, [(idx, iid)])
    return None

@rpc('PlayerSetting_SetShowCover')
def cover(ctx, a):
    return _one(ctx, a, COVER)

@rpc('PlayerSetting_SetShowNameCard')
def namecard(ctx, a):
    return _one(ctx, a, NAMECARD)

@rpc('PlayerSetting_SetShowBubble')
def bubble(ctx, a):
    return _one(ctx, a, BUBBLE)

@rpc('PlayerSetting_SetBirthday')
def birthday(ctx, a):
    a = a or {}
    m, d = int(a.get('nMouth') or 0), int(a.get('nDay') or 0)
    if not 1 <= m <= 12 or not 1 <= d <= 31:
        return '"tip.BadParam"'
    set_attrs(ctx, [(B_MONTH, m), (B_DAY, d), (B_SHOW, max(1, _list(ctx, 'ShowAttrs', 30)[B_SHOW - 1]))])
    return None

@rpc('PlayerSetting_SetBitthdayShow')
def birthday_show(ctx, a):
    set_attrs(ctx, [(B_SHOW, 1 if (a or {}).get('bShow') else 2)])
    return None

@rpc('Activity_BirthdayMail_Gain')
def birthday_mail(ctx, a):
    from . import gamedata
    year = a if isinstance(a, int) else int(a or 0) if not isinstance(a, dict) else 0
    if not any(int(r.get('Id') or 0) == year for r in gamedata.table('riki/wishmail')):
        return {'err': 'tip.BadParam'}
    if not ctx.account.get_attr(155, year):
        ctx.account.set_attr(155, year, 1); ctx.sync.attr(155, year, 1); ctx.dirty = True
    return {}
