"""Star Wish (event 34's Christmas tree in the dorm): client DLC/StarWish/*.lua, UMG/StarWish/*.
Attribute group 180: 1 season (dlc/starwish/main, set at login while open), 2 last score reward claimed (in order),
3 tree stage shown (storyquest TreeStage of the furthest done quest), 4 daily repeat-task bonus claimed (bits 1-3),
5 day those bonuses belong to (Snowpeak's own), 71-77 decoration worn per type (set by the client), 80+ owned
decorations (jigsaw id: sid 80 + id // 30, bit id % 30), 90+ story page rewards claimed (same packing),
100 + 3 * quest: progress, +1 reward claimed, +2 step bits.
Decorations are drawn with the event coin (main CashID {cash, cost per draw}), never twice; story quests open by
page date and previous quest; skipping one costs main Presence stamina. The daily repeat tasks are activity quests
(main RepeatQuest, 3 rewards a day, quests.py), each claimed one opens a bonus (RepeatQuestAward).
"""
import random
from . import gamedata, rewards
from .handlers import rpc
from .features import open_row

GID = 180
S_ACT, S_SCORE, S_STAGE, S_EXTRA, S_DAY, S_WEAR, S_JIGSAW, S_PAGE, S_QUEST = 1, 2, 3, 4, 5, 70, 80, 90, 100
DAILY_CLAIMS = 3

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    v = int(v) & 0xffffffff
    if _get(ctx, sid) != v:
        ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v); ctx.dirty = True

def _bit(ctx, base, i):
    return _get(ctx, base + i // 30) >> (i % 30) & 1

def _set_bit(ctx, base, i):
    _set(ctx, base + i // 30, _get(ctx, base + i // 30) | 1 << (i % 30))

def main():
    return open_row('dlc/starwish/main', 'StartTime', 'EndTime') or {}

def _cfg(ctx):
    return next((r for r in gamedata.table('dlc/starwish/main') if r.get('ID') == _get(ctx, S_ACT)), {})

def repeat_ids():
    return {int(i) for i in main().get('RepeatQuest') or []}

def _quests():
    return {int(r['ID']): r for r in gamedata.table('dlc/starwish/storyquest') if r.get('ID')}

def _today():
    from . import quests
    return quests.period_keys()[0] & 0xffffffff

def on_login(ctx):
    act = int(main().get('ID') or 0)
    _set(ctx, S_ACT, act)
    if act and _get(ctx, S_DAY) != _today():
        _set(ctx, S_EXTRA, 0); _set(ctx, S_DAY, _today())

# ---------- story quests ----------
def progress(ctx, qid):
    return _get(ctx, S_QUEST + 3 * qid)

def done(ctx, qid):
    q = _quests().get(qid)
    return bool(q) and progress(ctx, qid) >= int(q.get('CheckValue') or 1)

def _page_of(qid):
    return next((p for p in gamedata.table('dlc/starwish/storyquest_page') if qid in (p.get('Quests') or [])), None)

def _unlocked(ctx, qid):
    from . import clock
    q, page = _quests().get(qid), _page_of(qid)
    if not q or not page or not _get(ctx, S_ACT) or clock.now() < (clock.parse(page.get('Time')) or 0):
        return False
    return not q.get('Prequest') or done(ctx, int(q['Prequest']))

def _complete(ctx, qid, value):
    q = _quests().get(qid)
    if not q or done(ctx, qid) or not _unlocked(ctx, qid):
        return False
    _set(ctx, S_QUEST + 3 * qid, min(progress(ctx, qid) + max(1, value), int(q.get('CheckValue') or 1)))
    if done(ctx, qid) and int(q.get('TreeStage') or 0) > _get(ctx, S_STAGE):
        _set(ctx, S_STAGE, int(q['TreeStage']))
    return True

@rpc('StarWish_SetStoryQuestCompleted')
def set_completed(ctx, a):
    a = a or {}
    qid = int(a.get('nID') or 0)
    _complete(ctx, qid, int(a.get('Value') or 1))
    return {'nID': qid, 'bShowPop': bool(a.get('bShowPop'))}

@rpc('StarWish_AutoCompleteStoryQuest')
def auto_complete(ctx, a):
    qid = int((a or {}).get('nID') or 0)
    q, cost = _quests().get(qid), int(_cfg(ctx).get('Presence') or 0)
    if not q or done(ctx, qid) or not _unlocked(ctx, qid):
        return {'nID': qid, 'bAuto': False}
    if cost and not rewards.spend_vigor(ctx, cost):
        return {'nID': qid, 'bAuto': False, 'sErr': 'error.vigor_not_enough'}
    _complete(ctx, qid, int(q.get('CheckValue') or 1))
    return {'nID': qid, 'bAuto': True}

@rpc('StarWish_SetSubIDCompleted')
def set_sub(ctx, a):
    a = a or {}
    qid, pos = int(a.get('nID') or 0), int(a.get('nPos') or 0)
    if 0 < qid <= 1000 and 0 <= pos < 32:
        sid = S_QUEST + 3 * qid + 2
        _set(ctx, sid, _get(ctx, sid) | 1 << pos if a.get('v', 1) else _get(ctx, sid) & ~(1 << pos))
    return {'nID': qid, 'nPos': pos, 'bShowPop': bool(a.get('bShowPop'))}

@rpc('StarWish_CleanSubIDCompleted')
def clean_sub(ctx, a):
    qid = int((a or {}).get('nID') or 0)
    if 0 < qid <= 1000:
        _set(ctx, S_QUEST + 3 * qid + 2, 0)
    return {'nID': qid}

def _grant(ctx, award):
    award = [award] if award and not isinstance(award[0], list) else award or []
    return [x[:5] for x in award if len(x) >= 5 and rewards.grant(ctx, x[:4], x[4])]

@rpc('StarWish_GetStoryQuestAward')
def quest_award(ctx, a):
    got, ids = [], []
    for qid in (a or {}).get('tbID') or []:
        qid = int(qid)
        if done(ctx, qid) and not _get(ctx, S_QUEST + 3 * qid + 1):
            _set(ctx, S_QUEST + 3 * qid + 1, 1)
            got += _grant(ctx, _quests()[qid].get('Award')); ids.append(qid)
    return {'tbAward': got, 'tbID': ids}

@rpc('StarWish_GetStoryPageAward')
def page_award(ctx, a):
    pid = int((a or {}).get('nID') or 0)
    page = next((p for p in gamedata.table('dlc/starwish/storyquest_page') if p.get('ID') == pid), None)
    if not page or _bit(ctx, S_PAGE, pid) or not all(done(ctx, int(q)) for q in page.get('Quests') or []):
        return {'nID': pid, 'tbAward': []}
    _set_bit(ctx, S_PAGE, pid)
    return {'nID': pid, 'tbAward': _grant(ctx, page.get('Award'))}

# ---------- decorations ----------
@rpc('StarWish_LotteryJigsaw')
def lottery(ctx, a):
    cash = _cfg(ctx).get('CashID') or []
    times = max(1, int((a or {}).get('nTimes') or 1))
    left = [int(r['ID']) for r in gamedata.table('dlc/starwish/jigsaw') if r.get('ID') and not _bit(ctx, S_JIGSAW, int(r['ID']))]
    times = min(times, len(left))
    if len(cash) < 2 or not times:
        return {'sError': 'tip.NotEnoughItem'}
    sid, cost = int(cash[0]) * 2 + 1, int(cash[1])
    have = ctx.account.get_attr(rewards.CURRENCY_GROUP, sid)
    times = min(times, have // cost) if cost else times
    if times <= 0:
        return {'sError': 'tip.NotEnoughItem'}
    ctx.account.set_attr(rewards.CURRENCY_GROUP, sid, have - times * cost); ctx.sync.attr(rewards.CURRENCY_GROUP, sid, have - times * cost)
    drawn = random.sample(left, times)
    for j in drawn:
        _set_bit(ctx, S_JIGSAW, j)
    return {'tbJigsaw': drawn}

def score(ctx):
    return sum(int(r.get('Score') or 0) for r in gamedata.table('dlc/starwish/jigsaw') if r.get('ID') and _bit(ctx, S_JIGSAW, int(r['ID'])))

@rpc('StarWish_GetScoreAward')
def score_award(ctx, a):
    got, have = [], score(ctx)
    for r in sorted(gamedata.table('dlc/starwish/score_award'), key=lambda r: r.get('ID') or 0):
        if int(r.get('ID') or 0) > _get(ctx, S_SCORE) and int(r.get('Score') or 0) <= have:
            _set(ctx, S_SCORE, int(r['ID']))
            got += _grant(ctx, r.get('Award'))
    return {'tbAwardList': got}

# ---------- daily repeat tasks ----------
def _claimed_today(ctx):
    from . import quests
    return sum(quests.get(ctx.account, quests.G_QUEST, i)[1] for i in repeat_ids())

@rpc('StarWish_GetRepeatQuestAward')
def repeat_award(ctx, a):
    from . import quests
    q = {r['ID']: r for r in gamedata.table('achievement/activity_quest') if 'ID' in r}
    got, ids = [], []
    for i in (a or {}).get('tbTaskID') or []:
        i = int(i)
        if i in repeat_ids() and i in q and _claimed_today(ctx) < DAILY_CLAIMS:
            g = quests._claim(ctx, quests.G_QUEST, i, q[i])
            if g is not None:
                got += g; ids.append(i)
    return {'tbAward': got, 'tbID': ids}

@rpc('StarWish_GetRepeatQuestExtraAward')
def repeat_extra(ctx, a):
    pos = int((a or {}).get('nPos') or 0)
    bonus = _cfg(ctx).get('RepeatQuestAward') or []
    if not 1 <= pos <= min(len(bonus), DAILY_CLAIMS) or _claimed_today(ctx) < pos or _get(ctx, S_EXTRA) >> pos & 1:
        return {'nPos': pos, 'tbAward': []}
    _set(ctx, S_EXTRA, _get(ctx, S_EXTRA) | 1 << pos)
    return {'nPos': pos, 'tbAward': _grant(ctx, bonus[pos - 1])}

@rpc('StarWish_GetAllCompleteAward')
def all_complete(ctx, a):
    """Every story quest done: the tree keepsake (main DormGift, furniture). The client then places it in the hall."""
    cfg = _cfg(ctx)
    gift = cfg.get('DormGift') or []
    if len(gift) < 4 or not all(done(ctx, int(q)) for q in cfg.get('StoryQuest') or []):
        return {}
    if not ctx.account.find_stack(*gift[:4]):
        rewards.grant(ctx, gift[:4], 1)
    return {'tbAward': [list(gift[:4]) + [1]]}

@rpc('StarWish_CompleteShareAchievement')
def share(ctx, a):
    return {}
