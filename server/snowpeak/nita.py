"""Board game activity (event 27): client Activity/NitaMonolopy.lua, UMG/NitaMonopoly/*.
The client plays the board and saves its game after every step (NitaMonolopy_DumpGame): the game into string
attribute 102/1, each visited cell into 102/(10+cell). A finished game's leaf money becomes tree-house EX
(attribute 159/1; the original server's exact rate is unknown, Snowpeak counts 1 EX per leaf coin), up to the
timeline's limit for the date (activity/nita_monopoly/timeline MaxTreeEx; all dates are past offline, so the last
limit); 159/2 counts games played. Tree rewards (activity/nita_monopoly/tree, by row index from 1) are claimed once
each (159/10+index). The story choices (159/100+...) are set by the client itself.
"""
from . import clock, gamedata, rewards
from .handlers import rpc

GID, S_EX, S_ROUNDS, S_TREE = 159, 1, 2, 10
STR_GID, STR_GAME, STR_CELL = 102, 1, 10

def _set(ctx, sid, v):
    ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v); ctx.dirty = True

def _set_str(ctx, sid, s):
    ctx.account.set_str_attr(STR_GID, sid, s); ctx.sync.str_attr(STR_GID, sid, s); ctx.dirty = True

def max_ex(now=None):
    now, best = now or clock.now(), 0
    rows = sorted(gamedata.table('activity/nita_monopoly/timeline'), key=lambda r: r.get('Index') or 0)
    for r in rows:
        t = clock.parse(r.get('DateTime'))
        if t and t > now:
            break
        best = int(r.get('MaxTreeEx') or 0)
    return best or max((int(r.get('MaxTreeEx') or 0) for r in rows), default=0)

@rpc('NitaMonolopy_DumpGame')
def dump(ctx, a):
    a = a or {}
    if a.get('sGameData') is not None:
        _set_str(ctx, STR_GAME, a['sGameData'])
    cells = a.get('tbCellData') or {}
    items = cells.items() if isinstance(cells, dict) else enumerate(cells, 1)
    for k, s in items:
        if s is not None and str(k).lstrip('-').isdigit():
            _set_str(ctx, STR_CELL + int(k), s)
    return {'nUniqueNum': a.get('nUniqueNum')}

@rpc('NitaMonolopy_GameSettlement')
def settlement(ctx, a):
    money = max(0, int((a or {}).get('nMoney') or 0))
    ex = ctx.account.get_attr(GID, S_EX)
    new = max(ex, min(ex + money, max_ex()))
    _set(ctx, S_EX, new)
    _set(ctx, S_ROUNDS, ctx.account.get_attr(GID, S_ROUNDS) + 1)
    _set_str(ctx, STR_GAME, '')                       # the game is over: the next one starts fresh
    for sid in range(STR_CELL, STR_CELL + 64):
        if ctx.account.get_str_attr(STR_GID, sid):
            _set_str(ctx, sid, '')
    return {'nMoney': money, 'nEX': new - ex}

def _tree_claim(ctx, idx):
    rows = gamedata.table('activity/nita_monopoly/tree')
    if not (1 <= idx <= len(rows)):
        return None
    r = rows[idx - 1]
    if int(r.get('EX') or 0) <= 0 or ctx.account.get_attr(GID, S_EX) < int(r['EX']) or ctx.account.get_attr(GID, S_TREE + idx) > 0:
        return None
    got = [x[:5] for x in r.get('Rewards') or [] if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4])]
    _set(ctx, S_TREE + idx, 1)
    return got

@rpc('NitaMonolopy_GetTreeAward')
def tree_award(ctx, a):
    idx = int((a or {}).get('nTreeIdx') or 0)
    if _tree_claim(ctx, idx) is None:
        return {'sErr': 'ui.TxtNotOpen'}
    return {'nTreeIdx': idx}

@rpc('NitaMonolopy_GetAllTreeAward')
def tree_award_all(ctx, a):
    idxs, got = [], []
    for i in range(1, len(gamedata.table('activity/nita_monopoly/tree')) + 1):
        g = _tree_claim(ctx, i)
        if g is not None:
            idxs.append(i); got += g
    return {'tbTreeIdx': idxs, 'tbRewards': got}
