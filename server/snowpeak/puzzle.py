"""Puzzle (jigsaw "invite a character" activity, events 33/34/36): client Activity/JigsawPuzzle.lua, attribute
group 34.

sid 0 stamina spent toward the next key, 1/2 character received (bit per puzzle id, 1-30 / 31-60), 3/4 puzzle
completed (same bits), 10+id last hint time, 51+id first entry time, 100 + (id-1)*5 + k piece states (3 bits per
piece, 10 per word: 0 not got, 1 got, 2 placed). Keys (money type KeyID, attribute 1/KeyID*2+1) come from spending
stamina: one per ExchangeRate stamina, up to KeyLimit. A piece costs a key. The entry time is set before the
activity's start, which the client reads as "all phases open" (no waiting a week per phase).
Missions are activity quests (jigsawpuzzle TaskID): 376 place N pieces, 377 finish phase k, 378 finish the puzzle.
"""
import random
from . import clock, gamedata, quests, rewards
from .handlers import rpc

GID, S_OVER, S_GIRL, S_ACTIVE, S_HELP, S_ENTER, S_PIECE = 34, 0, 1, 3, 10, 51, 100

def conf(pid):
    return next((r for r in gamedata.table('activity/jigsaw_puzzle/jigsawpuzzle') if r.get('ScheduleID') == pid), None)

def pieces(pid):
    return {int(r['ID']): r for r in gamedata.table('activity/jigsaw_puzzle/jigsawpuzzle_piece') if r.get('ScheduleID') == pid}

def task_ids():
    return {t for r in gamedata.table('activity/jigsaw_puzzle/jigsawpuzzle') for t in r.get('TaskID') or []}

def _key():
    r = next((x for x in gamedata.table('activity/jigsaw_puzzle/jigsawpuzzle') if x.get('KeyID')), {})
    return int(r.get('KeyID') or 0), int(r.get('KeyLimit') or 0), int(r.get('ExchangeRate') or 0)

def _bitset(ctx, base, pid, on=True):
    sid, bit = (base, pid) if pid <= 30 else (base + 1, pid - 30)
    v = ctx.account.get_attr(GID, sid)
    v = v | 1 << bit if on else v & ~(1 << bit)
    ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v); ctx.dirty = True

def _bit(ctx, base, pid):
    sid, bit = (base, pid) if pid <= 30 else (base + 1, pid - 30)
    return ctx.account.get_attr(GID, sid) >> bit & 1

def state(ctx, pid, n):
    sid = S_PIECE + (pid - 1) * 5 + (n - 1) // 10
    return ctx.account.get_attr(GID, sid) >> ((n - 1) % 10 * 3) & 7

def set_state(ctx, pid, n, s):
    sid, sh = S_PIECE + (pid - 1) * 5 + (n - 1) // 10, (n - 1) % 10 * 3
    v = ctx.account.get_attr(GID, sid) & ~(7 << sh) | s << sh
    ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v); ctx.dirty = True

def on_vigor(ctx, n):
    """Stamina spent: keys at the exchange rate (called by rewards.spend_vigor)."""
    kid, limit, rate = _key()
    if not kid or rate <= 0:
        return
    over = ctx.account.get_attr(GID, S_OVER) + n
    keys, over = divmod(over, rate)
    ctx.account.set_attr(GID, S_OVER, over); ctx.sync.attr(GID, S_OVER, over)
    if keys:
        sid = kid * 2 + 1
        have = ctx.account.get_attr(rewards.CURRENCY_GROUP, sid)
        new = min(limit or have + keys, have + keys)
        ctx.account.set_attr(rewards.CURRENCY_GROUP, sid, new); ctx.sync.attr(rewards.CURRENCY_GROUP, sid, new)
    ctx.dirty = True

@rpc('JigsawPuzzle_GetGirl')
def get_girl(ctx, a):
    pid = int((a or {}).get('nId') or 0)
    c = conf(pid)
    if not c:
        return {'sErr': 'error.BadParam'}
    girl = c.get('RoleID') or []
    if not _bit(ctx, S_GIRL, pid):
        _bitset(ctx, S_GIRL, pid)
        ctx.account.set_attr(GID, S_ENTER + pid, 1); ctx.sync.attr(GID, S_ENTER + pid, 1)   # before the start: all phases open
        if len(girl) >= 4:
            from . import gacha
            gacha.give_character(ctx, tuple(girl[:4]))
    return {'nId': pid, 'tbGirl': girl}

@rpc('JigsawPuzzle_GetPiece')
def get_piece(ctx, a):
    a = a or {}
    pid, stage, n = int(a.get('nId') or 0), int(a.get('nStage') or 1), max(1, int(a.get('nNum') or 1))
    c = conf(pid)
    if not c or not _bit(ctx, S_GIRL, pid):
        return {'sErr': 'error.BadParam'}
    kid = _key()[0]
    have = ctx.account.get_attr(rewards.CURRENCY_GROUP, kid * 2 + 1) if kid else n
    pool = [p for st in (c.get('PhasePiece') or [])[:stage] for p in st if state(ctx, pid, p) == 0]
    take = random.sample(pool, min(n, len(pool), have))
    if not take:
        return {'sErr': 'jigsawpuzzle.jigsawpuzzle_ui8'}
    if kid:
        ctx.account.set_attr(rewards.CURRENCY_GROUP, kid * 2 + 1, have - len(take))
        ctx.sync.attr(rewards.CURRENCY_GROUP, kid * 2 + 1, have - len(take))
    pc = pieces(pid)
    for p in take:
        set_state(ctx, pid, p, 1)
        g = (pc.get(p) or {}).get('ItemID') or []
        if len(g) >= 4:
            rewards.grant(ctx, g[:4], g[4] if len(g) > 4 else 1)
    return {'nId': pid, 'tbGet': take}

@rpc('JigsawPuzzle_PutPiece')
def put_piece(ctx, a):
    a = a or {}
    pid, n = int(a.get('nActId') or 0), int(a.get('nId') or 0)
    if state(ctx, pid, n) != 1:
        return {'sErr': 'error.BadParam'}
    set_state(ctx, pid, n, 2)
    quests.event(ctx, 376, 1, ('puz', pid))
    for k, st in enumerate((conf(pid) or {}).get('PhasePiece') or [], 1):
        if n in st and all(state(ctx, pid, p) == 2 for p in st):
            quests.event(ctx, 377, 1, ('puzphase', pid, k))
    return {'nId': n, 'nActId': pid}

@rpc('JigsawPuzzle_SetActive')
def set_active(ctx, a):
    pid = int((a or {}).get('nId') or 0)
    if not _bit(ctx, S_ACTIVE, pid):
        _bitset(ctx, S_ACTIVE, pid)
        quests.event(ctx, 378, 1, ('puz', pid))
    return {'nId': pid}

@rpc('JigsawPuzzle_UseHelp')
def use_help(ctx, a):
    a = a or {}
    pid = int(a.get('nActId') or 0)
    ctx.account.set_attr(GID, S_HELP + pid, clock.now()); ctx.sync.attr(GID, S_HELP + pid, clock.now()); ctx.dirty = True
    return {'nActId': pid, 'nId': int(a.get('nId') or 0)}

@rpc('JigsawPuzzle_GetReward')
def get_reward(ctx, a):
    a = a or {}
    ids = [int(a['nId'])] if a.get('nId') else [t for t in (conf(int(a.get('nActId') or 0)) or {}).get('TaskID') or []]
    return {'tbReward': quests.claim_quests(ctx, ids)}

@rpc('JigsawPuzzle_EnterLog')
def enter_log(ctx, a):
    ctx.reply_api = False
