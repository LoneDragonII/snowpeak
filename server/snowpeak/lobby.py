"""Lobby (main screen) settings: the interactive 3D scene and the random lobby character / scene / CG lists.

Client: Script/Preview/PreviewMain.lua and Script/Preview/RandomShowGirl.lua. Saved as attributes:
  group 132 (PreviewMain.GID) sid 1 = chosen scene id (table main/scene_change; 0 = default)
  group 139 (RandomShowGirl.GID): sids 0..300 random lobby outfits (item ids, form in group 188 at the same sid),
    401..500 random interactive scenes (scene ids), 600..900 random outfits in stages (item ids),
    901 background mode (0 = 3D, 1 = 2D CG), 1000..2000 random CG backgrounds.
Only ChangeMainScene has a client reply handler; the RandomShowGirl_* calls are fire-and-forget.

ReqEntranceGreenLevel (interactive scenes' age gate overrides, Preview/PreviewSkin.lua) gets no overrides, so the
table values stand."""
from . import gamedata
from .handlers import rpc

SCENE_GID, SID_MAIN_SCENE = 132, 1
RAND_GID, FORM_GID = 139, 188
GIRLS, MAIN_SKINS, LEVEL_SKINS, CGS = (0, 300), (401, 500), (600, 900), (1000, 2000)
SID_BG_MODE = 901

def _set(ctx, gid, sid, val):
    if ctx.account.get_attr(gid, sid) != int(val):
        ctx.account.set_attr(gid, sid, val); ctx.sync.attr(gid, sid, val)
        ctx.dirty = True

def _write_range(ctx, rng, values, gid=RAND_GID):
    """Write values from the range start, zero every other non-zero sid in the range."""
    lo, hi = rng
    values = [int(v) for v in values][:hi - lo + 1]
    for i, v in enumerate(values):
        _set(ctx, gid, lo + i, v)
    for sid in range(lo + len(values), hi + 1):
        if ctx.account.get_attr(gid, sid):
            _set(ctx, gid, sid, 0)

@rpc('ChangeMainScene')
def change_main_scene(ctx, a):
    nid = int((a or {}).get('nId') or 0)
    row = gamedata.by_id('main/scene_change', 'Id').get(nid)
    if not row:
        return {'sErr': 'ui.TxtNotOpen'}
    unlock = row.get('UnlockItem')
    if unlock and not ctx.account.find_stack(*unlock[:4]):
        return {'sErr': 'ui.TxtNotOpen'}
    _set(ctx, SCENE_GID, SID_MAIN_SCENE, nid)
    if (a or {}).get('bClearRandom'):
        _write_range(ctx, MAIN_SKINS, [])
        _write_range(ctx, CGS, [])
    return {}

@rpc('RandomShowGirl_Set')
def random_girl_set(ctx, a):
    ids, forms = (a or {}).get('tbItemId') or [], (a or {}).get('tbForm') or []
    ids = [i for i in ids if ctx.account.item(i)]
    _write_range(ctx, GIRLS, ids)
    _write_range(ctx, GIRLS, [int(f) for f in forms][:len(ids)], gid=FORM_GID)
    ctx.reply_api = False

@rpc('RandomShowGirl_SetMainBg')
def random_main_bg(ctx, a):
    b3d, ids = bool((a or {}).get('b3D')), (a or {}).get('tbId') or []
    _write_range(ctx, MAIN_SKINS if b3d else CGS, ids)
    _write_range(ctx, CGS if b3d else MAIN_SKINS, [])
    _set(ctx, RAND_GID, SID_BG_MODE, 0 if b3d else 1)
    ctx.reply_api = False

@rpc('RandomShowGirl_SetGirlSkinInLevel')
def random_level_skins(ctx, a):
    _write_range(ctx, LEVEL_SKINS, [i for i in (a or []) if ctx.account.item(i)])
    ctx.reply_api = False

# ---------- outfit interactive rooms (Script/Preview/PreviewSkin.lua) ----------
CONFESSION_SID_OFFSET = 10      # attr 132, sid = manifestation nOrder + 10: 1 once its confession scene was finished

@rpc('EnterGirlRoom')
def enter_girl_room(ctx, a):
    a = a or {}
    card, skin = ctx.account.item(a.get('nCardId') or 0), ctx.account.item(a.get('nSkinId') or 0)
    if not card or not skin:
        return {'bOpen': False}
    return {'bOpen': True, 'nCardId': card['Id'], 'nSkinId': skin['Id']}

@rpc('RecordConfession')
def record_confession(ctx, a):
    idx = int((a or {}).get('nIdx') or 0)
    if 0 < idx < 1000:
        _set(ctx, SCENE_GID, idx + CONFESSION_SID_OFFSET, 1)
    return {}

@rpc('GirlRoomLog')
def girl_room_log(ctx, a):
    ctx.reply_api = False       # telemetry only

@rpc('ReqEntranceGreenLevel')
def entrance_green_level(ctx, a):
    return []
