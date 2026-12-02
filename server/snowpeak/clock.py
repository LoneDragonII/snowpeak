"""The server's clock. Normally real time; when an event is selected (events.py) it runs at a virtual date inside
that event's original period, so the client (whose clock is the login Timestamp) opens the event and everything
dated with it: its features, shop, missions and the banners of that time.

Everything in the server that stores or compares game timestamps uses now(). The daily login reward deliberately
keeps the real date (daily.py), so switching events can't be used to collect it twice.

Calendar time is the game's time zone, not the PC's: the client reads every table date ([202610270000]) and every
"today"/04:00 reset in the server's zone (login TimeZone, hours; Misc/ZoneTime.lua), UTC+8 like the official
servers. The login always sends ZONE_HOURS and parse()/local()/dt() use it, so both sides agree on every date
(a PC at UTC+5 put a re-dated activity's start 3 hours off, and the client called it unavailable).
"""
import calendar, datetime, time

ZONE_HOURS = 8
ZONE = ZONE_HOURS * 3600
_offset = 0

def now():
    return int(time.time()) + _offset

def set_offset(seconds):
    global _offset
    _offset = int(seconds)

def offset():
    return _offset

def parse(v):
    """'[202308071000]' / '202308071000' / 'YYYY-MM-DD HH:MM' (game zone) -> unix seconds, 0 if empty/invalid."""
    s = str(v or '').strip().strip('[]').split('|')[0].strip()
    for fmt in ('%Y%m%d%H%M', '%Y-%m-%d %H:%M', '%Y-%m-%d'):
        try:
            return calendar.timegm(time.strptime(s, fmt)) - ZONE
        except ValueError:
            pass
    return 0

def local(t):
    """time.struct_time of unix time t in the game zone."""
    return time.gmtime(int(t) + ZONE)

def dt(t):
    """Naive datetime of unix time t in the game zone (wall clock of the official servers)."""
    return datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=int(t) + ZONE)

def stamp(t):
    """Unix time t as the tables write it, YYYYmmddHHMM in the game zone."""
    return time.strftime('%Y%m%d%H%M', local(t))
