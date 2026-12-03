"""Activities (client Script/Activity/Activity.lua, Sign.lua): login sign-ins, red-dot flags, activity rewards.

State: attribute group 50 (Activity.nGroupId), sid = activity id * 10 + pos:
  pos 0 open time (the activity's start, 1 when it has none; the client calls the activity unavailable while this
  differs from its own start by more than an hour, so it follows the start when the event pak re-dates a past
  activity, e.g. an official 2023 value for event 1's trials), pos 1 flags (bit 0 red dot seen, bit 1 "new" seen),
  pos 3 (DIY 1) sign-ins claimed so far, pos 4 (DIY 2) today's sign-in: 0 not yet, 2 claimed,
  pos 5 (DIY 3, Snowpeak) the day of the last claim (days since 1970, server clock), for the daily reset.
Sign-ins: activity/sign/signday (30-day "daily", reply DaySign) and activity/sign/signshort (7/14-day, reply
ShortSign); the client shows a day as claimed when claimed >= day, so a claim gives day claimed+1.
Activity quests (Class activity_quest: Normal/Daily/Weekly activity quests, group 7) are claimed by nQuestId or
Activity_QuickQuestAward; diy_ssr (choose one of CustomData[2] by nIndex) and free_items (CustomData[1]) once each
(DIY 1); monthcard_reward (CustomData[1]) once while the monthly card is active. The 30-day sign-in also pays the
monthly card's daily reward while the card is active (rewards.monthcard_daily). Other kinds get an empty Activity_UpdateActiveWidget.
"""
import time
from . import clock, gamedata, rewards
from .handlers import rpc

GID, STEP = 50, 10
POS_OPEN, POS_FLAGS, POS_CLAIMED, POS_TODAY, POS_LASTDAY = 0, 1, 3, 4, 5
DAY = 86400

def _sid(aid, pos):
    return int(aid) * STEP + pos

def _get(ctx, aid, pos):
    return ctx.account.get_attr(GID, _sid(aid, pos))

def _set(ctx, aid, pos, v):
    if _get(ctx, aid, pos) != int(v):
        ctx.account.set_attr(GID, _sid(aid, pos), v); ctx.sync.attr(GID, _sid(aid, pos), v)
        ctx.dirty = True

def activity(aid):
    return gamedata.by_id('activity/activities', 'Id').get(int(aid or 0))

def sign_rewards(aid, kind):
    """{day: [[g,d,p,l,n], ...]} for kind 'day' (signday) or 'short' (signshort)."""
    rows = gamedata.table('activity/sign/signday' if kind == 'day' else 'activity/sign/signshort')
    return {int(r['DayId']): r.get('SignReward') or [] for r in rows if r.get('ActivityId') == int(aid)}

def _today():
    return clock.now() // DAY

def _open(ctx, aid):
    start = clock.parse((activity(aid) or {}).get('StartTime')) or 1
    if abs(_get(ctx, aid, POS_OPEN) - start) > 3600:
        _set(ctx, aid, POS_OPEN, start)

def _daily_reset(ctx, aid):
    if _get(ctx, aid, POS_TODAY) and _get(ctx, aid, POS_LASTDAY) != _today():
        _set(ctx, aid, POS_TODAY, 0)

@rpc('Activity_Refresh')
def refresh(ctx, a):
    aid = int((a or {}).get('nId') or 0)
    if activity(aid):
        _open(ctx, aid)
        _daily_reset(ctx, aid)
    ctx.reply_api = False

@rpc('Activity_Flag')
def flag(ctx, a):
    a = a or {}
    aid, bit = int(a.get('nId') or 0), int(a.get('nType') or 0)
    if activity(aid) and 0 <= bit < 8:
        _set(ctx, aid, POS_FLAGS, _get(ctx, aid, POS_FLAGS) | (1 << bit))
    ctx.reply_api = False

@rpc('Activity_GetAward')
def get_award(ctx, a):
    a = a or {}
    aid, ntype = int(a.get('nId') or 0), int(a.get('nType') or 0)
    for kind, reply in (('short', 'ShortSign'), ('day', 'DaySign')):
        table = sign_rewards(aid, kind)
        if not table:
            continue
        _open(ctx, aid)
        _daily_reset(ctx, aid)
        ctx.reply_api = reply
        if _get(ctx, aid, POS_TODAY):
            return {'nId': aid, 'nType': ntype, 'tbRewards': [], 'sErr': 'tip.today_alreaded_signed'}
        day = _get(ctx, aid, POS_CLAIMED) + 1
        if day not in table:
            return {'nId': aid, 'nType': ntype, 'tbRewards': []}
        got = []
        for r in table[day]:
            if len(r) >= 5 and rewards.grant(ctx, r[:4], r[4]):
                got.append(list(r[:5]))
        if kind == 'day' and rewards.monthcard_active(ctx):
            got += rewards.monthcard_daily(ctx)
        _set(ctx, aid, POS_CLAIMED, day)
        _set(ctx, aid, POS_TODAY, 2)
        _set(ctx, aid, POS_LASTDAY, _today())
        return {'nId': aid, 'nType': ntype, 'tbRewards': got}
    ctx.reply_api = 'Activity_UpdateActiveWidget'
    row = activity(aid) or {}
    if a.get('nQuestId'):
        return {'nId': aid, 'tbRewards': _claim_quests(ctx, aid, [a['nQuestId']])}
    if _get(ctx, aid, POS_CLAIMED):
        return {'nId': aid, 'tbRewards': []}
    data = row.get('CustomData') or []
    pick = None
    if row.get('Class') == 'diy_ssr' and len(data) > 1:
        idx = int(a.get('nIndex') or 0)
        pick = data[1][idx - 1] if 0 < idx <= len(data[1]) else None
    elif row.get('Class') == 'monthcard_reward' and data and rewards.monthcard_active(ctx):
        pick = data[0]
    elif row.get('Class') == 'free_items' and data:
        pick = data[0]
    if not pick or len(pick) < 5:
        return {'nId': aid, 'tbRewards': []}
    from .items import _give
    got = _give(ctx, pick[:5])
    _set(ctx, aid, POS_CLAIMED, 1)
    return {'nId': aid, 'tbRewards': [got] if got else []}

def quest_ids():
    now, out = clock.now(), set()
    for r in gamedata.table('activity/activities'):
        if r.get('Class') in ('activity_quest', 'activity_quest_return'):
            a, b = clock.parse(r.get('StartTime')), clock.parse(r.get('EndTime'))
            if (not a or a <= now) and (not b or now < b):
                out |= {int(i) for k in ('Normal', 'Daily', 'Weekly') for i in r.get(k) or []}
    return out

def _claim_quests(ctx, aid, ids):
    from . import quests
    q = {r['ID']: r for r in gamedata.table('achievement/activity_quest') if 'ID' in r}
    got = []
    for i in ids:
        if int(i) in q:
            got += quests._claim(ctx, quests.G_QUEST, int(i), q[int(i)]) or []
    return got

@rpc('Activity_QuickQuestAward')
def quick_quest(ctx, a):
    a = a or {}
    return {'nId': a.get('nId'), 'tbRewards': _claim_quests(ctx, int(a.get('nId') or 0), a.get('tbIdList') or [])}

# ---------- activity pop-ups (client Activity/Activityface.lua, attribute group 60) ----------
# sid 0 = data version (1); sid <activity id> = bit 0 "don't show for 7 days", bits 1-5 times shown,
# bits 6-30 the day shown as yymmdd. The reply tells the client which pop-up to open (nType 1) or refresh (3).
FACE_GID, FACE_VERSION = 60, 1

@rpc('ActivityFace_Update')
def activity_face_update(ctx, a):
    a = a or {}
    nid, kind = int(a.get('nId') or 0), int(a.get('nType') or 0)
    if not 0 < nid <= 65535:
        return {}
    acc = ctx.account
    if acc.get_attr(FACE_GID, 0) != FACE_VERSION:
        acc.set_attr(FACE_GID, 0, FACE_VERSION); ctx.sync.attr(FACE_GID, 0, FACE_VERSION)
    v = acc.get_attr(FACE_GID, nid)
    flag, count = v & 1, (v >> 1) & 0x1f
    if kind == 1:
        count = min(count + 1, 31)
    elif kind == 2:
        count = 0
    elif kind == 3:
        flag = 1 if a.get('bFlag') else 0
    day = int(time.strftime('%y%m%d', clock.local(clock.now())))
    v = flag | count << 1 | day << 6
    acc.set_attr(FACE_GID, nid, v); ctx.sync.attr(FACE_GID, nid, v)
    ctx.dirty = True
    return {'nId': nid, 'nType': kind, 'nFaceId': nid}
