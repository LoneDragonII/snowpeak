"""Event features and minigames: the shared parts.

Open checks: most event features ask the server whether they are open (X_CheckOpenAct) and get back the open
schedule row of their own time table {bOpen, nId, nStartTime/nBeginTime, nEndTime}. The event pak re-dates the
chosen event's rows, so the open row is the one whose dates contain now.

Dono Duel (event 35): the season id lives in attribute group 185 sid 1 (DonoDuel.lua); DonoDuel_ClientCheck sets
it to the open season of dlc/DonoDuel/donoduel_season and returns {nActId, nOpenTime, nCloseTime}.

Calls no module handles yet get an empty reply under their own name (gameserver.py, config.py reply_unknown_calls),
so a screen waiting for an answer closes its loading spinner instead of hanging; levels then start and finish on the
client (combat is client-side), without server-side rewards until that feature gets its own handler.
"""
from . import clock, gamedata
from .handlers import rpc, HANDLERS

# api: (table, id column, start column, end column, reply id key, reply start key)
OPEN_CHECKS = {
    'AlienDefense_CheckOpenAct': ('dlc/AlienDefense/alienlist', 'Id', 'StartTime', 'EndTime', 'nId', 'nStartTime'),
    'StarWish_CheckOpenAct': ('dlc/starwish/main', 'ID', 'StartTime', 'EndTime', 'nID', 'nStartTime'),
}

def open_row(table, start, end):
    """The open row (latest start) of a schedule table, or None."""
    now, best = clock.now(), None
    for r in gamedata.table(table):
        a, b = clock.parse(r.get(start)), clock.parse(r.get(end))
        if a and b and a <= now < b and (not best or a >= clock.parse(best.get(start))):
            best = r
    return best

def _open_check(spec):
    table, idc, sc, ec, idk, sk = spec
    def handler(ctx, a):
        r = open_row(table, sc, ec)
        if not r:
            return {'bOpen': False}
        return {'bOpen': True, idk: r.get(idc), sk: clock.parse(r.get(sc)), 'nEndTime': clock.parse(r.get(ec))}
    return handler

for _api, _spec in OPEN_CHECKS.items():
    HANDLERS[_api] = _open_check(_spec)

# ---------- Dono Duel ----------
DONO_GID, DONO_SID_ACT = 185, 1

@rpc('DonoDuel_ClientCheck')
def dono_duel_check(ctx, a):
    r = open_row('dlc/DonoDuel/donoduel_season', 'OpenTime', 'CloseTime')
    if not r:
        return {'sError': 'ui.TxtNotOpen'}
    sid = int(r['SeasonID'])
    if ctx.account.get_attr(DONO_GID, DONO_SID_ACT) != sid:
        ctx.account.set_attr(DONO_GID, DONO_SID_ACT, sid); ctx.sync.attr(DONO_GID, DONO_SID_ACT, sid)
        ctx.dirty = True
    return {'nActId': sid, 'nOpenTime': clock.parse(r.get('OpenTime')), 'nCloseTime': clock.parse(r.get('CloseTime'))}

def on_login(ctx):
    """Assign the open Dono Duel season at login, so its entry in the event hub is unlocked; the dorm's message
    activity likewise and the dorm's daily parts (house.py), the Climb Tower, Alien Defense, Star Wish and Farm War seasons, the Seven Days day counter and the returning-player event (playerreturn.py,
    before this login's time is stored)."""
    from . import aliendefense, climbtower, farmwar, house, sevenday, starwish
    house.messages_on_login(ctx); house.drops_on_login(ctx); house.house_puzzle.on_login(ctx); house.house_life.talk_on_login(ctx); house.level_bonuses(ctx); climbtower.on_login(ctx); sevenday.on_login(ctx); aliendefense.on_login(ctx)
    starwish.on_login(ctx); farmwar.on_login(ctx)
    from . import fishing, levelmodes, vircapture
    fishing.on_login(ctx); vircapture.on_login(ctx); levelmodes.role_daily(ctx)
    from . import playerreturn
    playerreturn.on_login(ctx)
    r = open_row('dlc/DonoDuel/donoduel_season', 'OpenTime', 'CloseTime')
    if r and ctx.account.get_attr(DONO_GID, DONO_SID_ACT) != int(r['SeasonID']):
        ctx.account.set_attr(DONO_GID, DONO_SID_ACT, int(r['SeasonID'])); ctx.dirty = True
