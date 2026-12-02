"""Starting characters for a new account, given when the new-player prologue ends.

The official server hands them out itself (the client has no table for it). The earliest character items in a real
account show which: item 1 is card 1/2/1/1, then 1/8/1/1 a few items later. Both come with their default weapon and
outfit (gacha.give_character) and form team 1, so the lobby, the team screen and the first stages have someone.
"""
from . import gacha

STARTERS = [(1, 2, 1, 1), (1, 8, 1, 1)]
PROLOGUE_LAST = 50174         # last prologue level (client Chapter.lua); cleared = the prologue is over (group 22)

def has_cards(account):
    return any(int(it.get('Template', 0)) & 0xffff == 1 for it in account.p.get('Items', []))

def give(ctx):
    """Give the starters if the account has no character yet. Returns True if it did."""
    acc = ctx.account
    if has_cards(acc):
        return False
    for g in STARTERS:
        gacha.give_character(ctx, g)
    ids = [it['Id'] for g in STARTERS for it in acc.p['Items'] if int(it['Template']) == (g[3] << 48 | g[2] << 32 | g[1] << 16 | g[0])]
    ctx.lineups.append(acc.set_lineup(1, '', *(ids + [0, 0, 0])[:3]))
    ctx.dirty = True
    return True

def due(account):
    """At login: the prologue is over but the account still has no character (accounts from before this fix)."""
    return account.get_attr(22, PROLOGUE_LAST) > 0 and not has_cards(account)
