"""Logistics stages' guarantee (UMG/DungeonsSmap, Launch/Daily/Daily.lua): daily rows with Guarantee (6 and 7).
Attribute 102 [daily id] = chosen set (bits 16-31, daily/support_drop or dlc_support_drop SuitId) | runs (bits 0-15).
Every run of one of the row's chapters' levels adds 1 (sweeps add their count); at Guarantee runs the player claims a
gold logistics piece of the chosen set (support card, Particular = set, random slot) and the counter drops by Guarantee."""
import random
from . import gamedata, rewards
from .handlers import rpc

GID = 102

def _rows():
    return {r['ID']: r for r in gamedata.table('daily/daily') if r.get('Guarantee')}

def _suits(dlc):
    return [int(r['SuitId']) for r in gamedata.table('daily/dlc_support_drop' if dlc else 'daily/support_drop') if r.get('SuitId')]

def _row_of_level(lid):
    chapters = {int(c['ID']): c for c in gamedata.table('daily/daily_chapter')}
    for r in _rows().values():
        if any(lid in (chapters.get(int(c)) or {}).get('Level', []) for c in r.get('Chapter') or []):
            return r
    return None

def _set(ctx, did, v):
    v &= 0xffffffff
    ctx.account.set_attr(GID, did, v); ctx.sync.attr(GID, did, v); ctx.dirty = True

def on_runs(ctx, lid, n):
    r = _row_of_level(int(lid))
    if r:
        v = ctx.account.get_attr(GID, r['ID'])
        _set(ctx, r['ID'], (v & 0xffff0000) | min(0xffff, (v & 0xffff) + max(1, int(n))))

@rpc('Daily_SetSelectSuit')
def select_suit(ctx, a):
    a = a or {}
    did, suit = int(a.get('Type') or 0), int(a.get('Suit') or 0)
    r = _rows().get(did)
    if not r or suit not in _suits(r['ID'] == 7 or a.get('bDlc')):
        return {}
    v = ctx.account.get_attr(GID, did)
    _set(ctx, did, (v & 0xffff) | suit << 16)
    return {'SuitId': suit}

@rpc('Daily_GetGuaranteeReward')
def claim(ctx, a):
    a = a or {}
    did = int(a.get('Type') or 0)
    r = _rows().get(did)
    if not r:
        return None
    v = ctx.account.get_attr(GID, did)
    suit, runs, need = v >> 16, v & 0xffff, int(r['Guarantee'])
    if runs < need or not suit:
        return None
    cards = [c for c in gamedata.table('item/templates/support_card')
             if c.get('Genre') == 3 and c.get('Particular') == suit and c.get('Color') == 5 and c.get('Level') == 1]
    if not cards:
        return None
    c = random.choice(cards)
    g = [c['Genre'], c['Detail'], c['Particular'], c['Level']]
    if not rewards.grant(ctx, g, 1):
        return None
    _set(ctx, did, suit << 16 | runs - need)
    return {'SuitId': suit, 'tbItem': [g + [1]]}
