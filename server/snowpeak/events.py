"""Past events, playable whenever the player wants, on the real clock.

The 3.6 client contains all 24 major events (table dlc/dlc_activities: DLC1..DLC36) with every feature dated in its
own tables. The launcher builds an event pak for the chosen event (tools/build_event_pak.py): every table row of that
event's period opens from the day it was chosen until 2099, so all of it (story parts, shop, missions, minigames,
banners, battle pass season of that time) is open at once, and the server runs on real time, so days, weeks and
months pass normally (daily resets, shop rotations). The server reads the same re-dated tables
(data/overrides_event, snowpeak/gamedata.py).

Selection: data/event.json {"event": <id>, "since": <unix time the event opens from>, "date": null}; no file or
"event": null = no event. Set it with tools/pick_event.py or the launcher window; it takes effect at the next start.
Old mode, still available: "date": "YYYY-MM-DD HH:MM" (tools/pick_event.py --date) runs the server's clock at that
moment inside the event instead (no event pak; content opens as it did on that day, and days never pass).

Client side (Script/DLC/DLC_Logic.lua): the current event is attribute group 15 sid 1 (DLC_Logic.ActId) when set,
otherwise the event whose EnterStart..CloseEnd contains "now". DLC_SyncTime pushes event dates (sent at login, like
the official server). DLCLogic_CheckOpenAct {bOpen} gates entering the hub.
"""
import json, os, time
from . import clock, gamedata
from .handlers import rpc

# Events whose hub screen is gone from the game files (removed before 3.5; only their scripts remain; checked against
# UI/UMG and the client's UI/Config/UIConfig in 3.5 and 3.6). Opening them shows an empty box or a black screen.
# value: (event to run instead or None, where the content is now); {N} = event N's name (tools/pick_event.py fills it in)
NO_HUB = {
    1: (None, 'its event screen was removed from the game in an earlier update'),
    2: (None, 'its story is now main story chapter 11'),
    3: (31, 'played as the official rerun inside {31}'),
    4: (None, 'its story is now main story chapter 12'),
}

LEGACY_PAK = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'work', 'v36_run', 'Game', 'Content',
                          'Paks', 'mods', 'Patch_Snowpeak_Legacy-Universal_96_P.pak')

def no_hub():
    """NO_HUB, or nothing once tools/build_legacy_ui_pak.py has put the 1.4 hub screens back into the run copy."""
    return {} if os.path.exists(LEGACY_PAK) else NO_HUB

# Events whose own hub works but whose shop screen was later reused for their official rerun (client
# UMG/DlcN/umg_dlcN_shop.lua reads FormerDlc): the shop only opens inside the event that hosted the rerun.
RERUN_NOTE = {
    7: 'its shop opens in its official rerun inside {28} (event 28)',
    11: 'its shop opens in its official rerun inside {33} (event 33)',
    36: 'also opens the smaller activities, shops and seasons of June to December 2026',
}

DATA = os.environ.get('SNOWPEAK_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))
PATH = os.path.join(DATA, 'event.json')
DLC_GID, DLC_ACT_SID = 15, 1
DAY = 86400
SESSION = 12 * 3600          # content counted by sweet_spot must stay open this long

def events():
    """{id: row} from dlc/dlc_activities."""
    return {int(r['ID']): r for r in gamedata.table('dlc/dlc_activities') if str(r.get('ID', '')).strip().isdigit()}

def times(row):
    return {k: clock.parse(row.get(src)) for k, src in
            (('nStartTime', 'StartTime'), ('nEndTime', 'EndTime'), ('nEnterStartTime', 'EnterStartTime'),
             ('nCloseEndTime', 'CloseEndTime'))}

def selection():
    try:
        sel = json.load(open(PATH, encoding='utf-8'))
    except (OSError, ValueError):
        return None, None
    eid = sel.get('event')
    return (int(eid) if eid else None), sel.get('date')

def since():
    """Unix time the chosen event opens from (data/event.json "since"), 0 without an event."""
    try:
        sel = json.load(open(PATH, encoding='utf-8'))
    except (OSError, ValueError):
        return 0
    return int(sel.get('since') or 0) if sel.get('event') else 0

def select(eid, date=None):
    """Save the choice. Events without a hub screen redirect (NO_HUB) or are refused (ValueError)."""
    if eid in no_hub():
        target, why = NO_HUB[eid]
        if not target:
            raise ValueError(why)
        eid = target
    os.makedirs(DATA, exist_ok=True)
    prev, _ = selection()
    since = None
    if eid:                       # the event opens from the day before it was chosen (kept while it stays chosen)
        try:
            old = json.load(open(PATH, encoding='utf-8'))
        except (OSError, ValueError):
            old = {}
        since = old.get('since') if prev == eid and old.get('since') else \
            clock.parse(time.strftime('%Y-%m-%d', clock.local(time.time()))) - DAY
    tmp = PATH + '.tmp'
    json.dump({'event': eid, 'since': since, 'date': date}, open(tmp, 'w', encoding='utf-8'), indent=1)
    os.replace(tmp, PATH)

_RANGES = None

def dated_ranges():
    """(start, end) of every table row that carries two or more dates (event features, shops, chapters, missions,
    banners, sub-activities...), from the extracted tables. Cached for the process."""
    global _RANGES
    cache = os.path.join(DATA, 'cache', 'dated_ranges.json')
    stamp = os.path.getmtime(gamedata.ROOT) if os.path.exists(gamedata.ROOT) else 0
    if _RANGES is None and os.path.exists(cache):
        try:
            c = json.load(open(cache, encoding='utf-8'))
            if c.get('stamp') == stamp:
                _RANGES = [tuple(x) for x in c['ranges']]
        except (OSError, ValueError):
            pass
    if _RANGES is None:
        import re
        date = re.compile(r'(?<!\d)(20[2-3]\d[01]\d[0-3]\d[0-2]\d[0-5]\d)(?!\d)')
        out = []
        for root, _, files in os.walk(gamedata.ROOT):
            rel = os.path.relpath(root, gamedata.ROOT).replace(os.sep, '/')
            if rel.startswith(('all_language', 'language', 'dialogue')):
                continue
            for f in files:
                if not f.endswith('.json'):
                    continue
                try:
                    rows = json.load(open(os.path.join(root, f), encoding='utf-8'))
                except (OSError, ValueError):
                    continue
                for r in rows if isinstance(rows, list) else []:
                    ds = [clock.parse(d) for d in date.findall(json.dumps(r))]
                    ds = [d for d in ds if d]
                    if len(ds) >= 2 and max(ds) > min(ds):
                        out.append((min(ds), max(ds)))
        _RANGES = out
        try:
            os.makedirs(os.path.dirname(cache), exist_ok=True)
            json.dump({'stamp': stamp, 'ranges': out}, open(cache, 'w', encoding='utf-8'))
        except OSError:
            pass
    return _RANGES

def sweet_spot(row):
    """The moment inside the event's run when the most of its dated content is open (story parts, shops, missions,
    sub-activities, banners) and stays open for the next SESSION hours, checked hourly; ties go to the later moment.
    Content that ran outside the event's own period does not count."""
    t = times(row)
    lo, hi = t['nEnterStartTime'] or t['nStartTime'], t['nCloseEndTime'] or t['nEndTime']
    start, end = t['nStartTime'], t['nEndTime'] or hi
    mine = [(a, b) for a, b in dated_ranges() if a < hi and b > lo and b - a < 120 * DAY]
    best, best_n = end - 2 * DAY, -1
    for c in range(start + 3600, end, 3600):
        n = sum(1 for a, b in mine if a <= c and c + SESSION <= b)
        if n >= best_n:
            best, best_n = c, n
    return best

def virtual_date(row, date=None, real_now=None):
    """The virtual 'now' for an event: the given date, or its sweet spot (see sweet_spot)."""
    if not date:
        return sweet_spot(row)
    return clock.parse(date)

def _old_virtual_date(row, date=None, real_now=None):
    """Earlier rule: EndTime - 2 days at the real time of day."""
    real_now = real_now or time.time()
    if date:
        return clock.parse(date)
    t = times(row)
    day = t['nEndTime'] - 2 * DAY
    if day < t['nStartTime']:
        day = t['nStartTime'] + DAY // 2
    lt = clock.local(real_now)
    midnight = clock.parse(time.strftime('%Y-%m-%d', clock.local(day)))
    return int(midnight + lt.tm_hour * 3600 + lt.tm_min * 60 + lt.tm_sec)

def on_login(account, log=print):
    """Set the clock for this login and the current-event attribute. Returns the NtfScript pushes to send."""
    eid, date = selection()
    if eid in no_hub():                    # saved by an older version: follow the redirect, or use real time
        eid = NO_HUB[eid][0]
    evs = events()
    if eid and eid in evs and date:          # old mode: the clock runs at a chosen moment inside the event
        clock.set_offset(virtual_date(evs[eid], date) - int(time.time()))
        log(f'event {eid}: virtual date {time.strftime("%Y-%m-%d %H:%M", clock.local(clock.now()))}')
    elif eid and eid in evs:                 # event pak: everything of the event open, real time
        clock.set_offset(0)
        t = times(evs[eid])
        log(f'event {eid}: open until {time.strftime("%Y-%m-%d", clock.local(t["nCloseEndTime"] or t["nEndTime"]))}, real time')
    else:
        if eid:
            log(f'event {eid} not found in dlc/dlc_activities: real time')
        eid = 0
        clock.set_offset(0)
    account.set_attr(DLC_GID, DLC_ACT_SID, eid)
    return [('DLC_SyncTime', [dict(times(r), nId=i) for i, r in sorted(evs.items())])]

@rpc('DLCLogic_CheckOpenAct')
def check_open_act(ctx, a):
    eid = ctx.account.get_attr(DLC_GID, DLC_ACT_SID)
    row = events().get(eid)
    if not row:
        return {'bOpen': False}
    t = times(row)
    return {'bOpen': t['nEnterStartTime'] <= clock.now() < t['nCloseEndTime'], 'nId': eid}
