"""Event (DLC) story and stage levels (client Launch/Dlc/DLC_Chapter.lua, DLC_Level.lua).

Tables: dlc/dlc1/chapter/chapter (event chapters: Level list, StarAward, OpenTime) and dlc/dlc1/chapter/level (all
event levels of every event: ConsumeVigor, FirstDropID, Condition...). Progress uses the same attributes as main story
levels (group 21 stars/first clear, group 22 clear count), so handlers.chapter_settle does the work.
Star rewards claimed: bitmask in attribute group 30 (DLC_Chapter.GID_MASK), sid = chapter id.
Calls: DLC_Chapter_EnterLevel, DLC_Chapter_LevelSettlement (arrives through Chapter_DealLevelSettlement's sCmd),
DLC_Chapter_LevelFail, DLC_Chapter_STAR_AWARD [[chapterID, index], ...], DLC_Chapter_Mopup.
"""
import random
from . import gamedata, rewards
from .handlers import rpc, chapter_settle, GID_LEVEL, GID_PASS

GID_STAR_MASK = 30

def level(lid):
    return gamedata.by_id('dlc/dlc1/chapter/level').get(int(lid or 0))

def chapter(cid):
    return gamedata.by_id('dlc/dlc1/chapter/chapter').get(int(cid or 0))

def _cost(lv, mult):
    return sum((lv.get('ConsumeVigor') or [0, 0])[:2]) * mult

@rpc('DLC_Chapter_EnterLevel')
def enter(ctx, a):
    lv = level(a.get('nID'))
    if not lv:
        return {'sErr': 'tip.not_open'}
    mult = max(1, int(a.get('nMultiple') or 1))
    if not a.get('bFree') and rewards.vigor(ctx) < _cost(lv, mult):
        return {'sErr': 'error.vigor_not_enough'}
    seed = random.randint(1, 99999)
    ctx.session['level'] = {'kind': 'dlc', 'id': lv['ID'], 'seed': seed, 'mult': mult, 'free': bool(a.get('bFree')),
                            'team': a.get('nTeamID'), 'chapter': a.get('nChapterID')}
    return {'nSeed': seed}

@rpc('DLC_Chapter_LevelSettlement')
def settle(ctx, prm):
    return chapter_settle(ctx, prm or {}, ctx.session.pop('level', None), level=level)

@rpc('DLC_Chapter_LevelFail')
def fail(ctx, a):
    ctx.session.pop('level', None)
    ctx.reply_api = False          # no client handler

@rpc('DLC_Chapter_Mopup')
def mopup(ctx, a):
    """Sweep: one award list per run (same layout as the daily sweep). A stage counts as cleared by its clear count too:
    stages cleared on the official servers have no flag bits in group 21."""
    lv = level(a.get('nID'))
    mult = max(1, int(a.get('nMultiple') or 1))
    cleared = ctx.account.get_attr(GID_LEVEL, lv['ID']) >> 8 & 1 or ctx.account.get_attr(GID_PASS, lv['ID']) > 0 if lv else False
    if not lv or not cleared or rewards.vigor(ctx) < _cost(lv, mult):
        return {'nTeamID': a.get('nTeamID'), 'tbAward': []}
    runs = []
    for _ in range(mult):
        pending = {'id': lv['ID'], 'mult': 1, 'free': False}
        first, base, rnd = chapter_settle(ctx, {'nID': lv['ID']}, pending, level=level)
        runs.append(first + base + rnd)
    return {'nTeamID': a.get('nTeamID'), 'tbAward': runs}

@rpc('DLC_Chapter_STAR_AWARD')
def star_award(ctx, a):
    """[[chapterID, tierIndex], ...]: grant every reachable, unclaimed tier. StarAward = [[stars, [[g,d,p,l,n]...]], ...]"""
    acc = ctx.account
    got = []
    for pair in a or []:
        if not isinstance(pair, list) or len(pair) < 2:
            continue
        cid, idx = int(pair[0]), int(pair[1])      # idx: the client's 1-based tier index = the bit it checks
        ch = chapter(cid)
        tiers = (ch or {}).get('StarAward') or []
        if not ch or idx < 1 or idx > len(tiers) or not isinstance(tiers[idx - 1], list):
            continue
        tier = tiers[idx - 1]
        claimed = acc.get_attr(GID_STAR_MASK, cid)
        if claimed >> idx & 1:
            continue
        stars = sum(bin(acc.get_attr(GID_LEVEL, lid) & 0xff).count('1') for lid in ch.get('Level') or [])
        if stars < (tier[0] or 0):
            continue
        for r in (tier[1] if len(tier) > 1 else []):
            if rewards.grant(ctx, r[:4], r[4]):
                got.append(r)
        claimed |= 1 << idx
        acc.set_attr(GID_STAR_MASK, cid, claimed); ctx.sync.attr(GID_STAR_MASK, cid, claimed)
        ctx.dirty = True
    return {'tbAward': got}
