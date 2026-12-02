"""VirCapture missions (Achievement/Achievement_Vircapture.lua, dlc/vircapture/vircapture_mission + _time): attribute
group 133 [MissionID] = progress << 1 | claimed. The server can't count these mission types, so (like quests.py with
config quest_untracked_complete) missions of the open groups are set done when VirCapture opens: repeating ones
(RefreshRule 1 day, 2 week, 3 month, 3/4 with ResetDay those weekdays) each period, one-time ones quest_untracked_per_day per new day.
Calls carry the client id MissionID * 1000 + 133. Sid 40000 + MissionID keeps the period a repeating mission was last reset in, 39999 the day of the last one-time batch."""
import datetime
from . import clock, config, gamedata, quests
from .handlers import rpc

GID, STAMP, BATCH_DAY = 133, 40000, 39999

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    v = int(v) & 0xffffffff
    if _get(ctx, sid) != v:
        ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v); ctx.dirty = True

def _open_groups():
    now, out = clock.now(), set()
    for r in gamedata.table('dlc/vircapture/vircapture_mission_time'):
        a, b = clock.parse(r.get('StartTime')), clock.parse(r.get('EndTime'))
        if (not a or a <= now) and (not b or now < b):
            out.add(int(r['GroupID']))
    return out

def rows():
    g = _open_groups()
    return [r for r in gamedata.table('dlc/vircapture/vircapture_mission') if int(r.get('GroupID') or 0) in g]

def _period(r):
    day, week = quests.period_keys()
    rule = int(r.get('RefreshRule') or 0)
    if rule == 1:
        return day
    if rule == 2:
        return week
    d = datetime.date.fromordinal(day)
    if rule in (3, 4) and r.get('ResetDay'):
        return day - min((d.isoweekday() - int(x)) % 7 for x in r['ResetDay'])
    if rule == 3:
        return d.year * 12 + d.month
    return 0

def refresh(ctx):
    if not config.get('quest_untracked_complete'):
        return
    day = quests.period_keys()[0]
    budget = int(config.get('quest_untracked_per_day')) if _get(ctx, BATCH_DAY) != day else 0
    if budget:
        _set(ctx, BATCH_DAY, day)
    for r in sorted(rows(), key=lambda x: x['MissionID']):
        mid, need = int(r['MissionID']), int(r.get('CheckValue') or 1)
        p = _period(r)
        if p:
            if _get(ctx, STAMP + mid) != p:
                _set(ctx, STAMP + mid, p)
                _set(ctx, mid, need << 1)
        elif not _get(ctx, mid) and budget > 0:
            _set(ctx, mid, need << 1)
            budget -= 1

def _mid(n):
    n = int(n or 0)
    return n // 1000 if n >= 1000 else n

def _claim(ctx, mid):
    mid = _mid(mid)
    r = next((x for x in rows() if int(x['MissionID']) == mid), None)
    v = _get(ctx, mid)
    if not r or v & 1 or v >> 1 < int(r.get('CheckValue') or 1):
        return None
    from . import rewards
    got = [list(x[:5]) for x in r.get('Rewards') or [] if isinstance(x, list) and len(x) >= 5 and rewards.grant(ctx, x[:4], x[4])]
    _set(ctx, mid, v | 1)
    return got

@rpc('AchievementVirCapture_GetReward')
def get_reward(ctx, a):
    mid = int((a or {}).get('nId') or 0)
    return {'nId': mid, 'tbRewards': _claim(ctx, mid) or []}

@rpc('AchievementVirCapture_QuickGetReward')
def quick(ctx, a):
    ids, got = [], []
    for i in (a or {}).get('tbIdList') or []:
        g = _claim(ctx, int(i))
        if g is not None:
            ids.append(int(i)); got.append(g)
    return {'tbIdList': ids, 'tbRewards': got}
