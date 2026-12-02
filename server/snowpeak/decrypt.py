"""Hidden riddle series (DLC/Decrypt/DecryptLogic.lua, achievement/quest_s): attribute group 156,
3 * id + 1 progress, + 2 reward taken, + 3 step bits. A riddle's reward is given as soon as it is solved."""
from . import gamedata, rewards
from .handlers import rpc

GID = 156

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    v = int(v) & 0xffffffff
    if _get(ctx, sid) != v:
        ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v); ctx.dirty = True

def _row(qid):
    return next((r for r in gamedata.table('achievement/quest_s') if r.get('ID') == qid), None)

@rpc('DecryptLogic_SetCompleted')
def set_completed(ctx, a):
    a = a or {}
    qid = int(a.get('nID') or 0)
    r = _row(qid)
    if not r:
        return {}
    need = int(r.get('CheckValue') or 1)
    if any(_get(ctx, 3 * int(p) + 1) < int((_row(int(p)) or {}).get('CheckValue') or 1) for p in r.get('PreID') or []):
        return {}
    _set(ctx, 3 * qid + 1, min(need, _get(ctx, 3 * qid + 1) + max(1, int(a.get('Value') or 1))))
    if _get(ctx, 3 * qid + 1) < need or _get(ctx, 3 * qid + 2):
        return {}
    _set(ctx, 3 * qid + 2, 1)
    rw = r.get('Rewards') or []
    rw = [rw] if rw and not isinstance(rw[0], list) else rw
    got = [x[:5] for x in rw if len(x) >= 5 and rewards.grant(ctx, x[:4], x[4])]
    return {'nID': qid, 'tbRewards': got, 'nAdd': 1}

@rpc('DecryptLogic_SetSubIDCompleted')
def set_sub(ctx, a):
    a = a or {}
    qid, pos = int(a.get('nID') or 0), int(a.get('nPos') or 0)
    if qid and 0 <= pos < 32:
        sid = 3 * qid + 3
        _set(ctx, sid, _get(ctx, sid) | 1 << pos if a.get('v', 1) else _get(ctx, sid) & ~(1 << pos))
    return {}

@rpc('DecryptLogic_CleanSubIDCompleted')
def clean_sub(ctx, a):
    qid = int((a or {}).get('nID') or 0)
    if qid:
        _set(ctx, 3 * qid + 3, 0)
    return {}
