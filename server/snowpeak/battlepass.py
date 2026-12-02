"""Battle pass: the season of the chosen event (re-dated by tools/build_event_pak.py), earnable by playing.

Client (Script/BattlePass/BattlePass.lua): the open season is the battlepass/timelist row whose StartTime..EndTime
contains now (Coverage 0/2 for this client); rewards per level in battlepass/levellist (ID = season). State in
attribute group 25: sid 1 season, 2 pass (0 none, 1 basic, 2 premium), 3 season exp (level = exp // ExpStep),
4/5 daily/weekly task exp, 11 opened this season, 100/200 last level claimed on the normal/premium track.
Offline there is no payment, so the premium track is unlocked for every season. Exp comes from playing
(config.py bp_exp_*: stage clears, daily login) until the quest system adds the pass missions.
Calls: BattlePassLogic_ClientRefresh / FirstOpen / GetPassAward / QuickGetReward / BuyLevel; the screen refreshes
itself from the synced attributes (BPMain:OnReceiveUpdate), and shows tbAwards when given.
"""
from . import clock, config, gamedata, rewards
from .handlers import HANDLERS, rpc

GID = 25
S_SEASON, S_PASS, S_EXP, S_DAILY, S_WEEKLY, S_OPENED, S_NORMAL, S_ADV = 1, 2, 3, 4, 5, 11, 100, 200
PASS_PREMIUM = 2

def _set(ctx, sid, v):
    ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v)

def season():
    """The open season row for this (global) client, or None."""
    now = clock.now()
    for r in gamedata.table('battlepass/timelist'):
        if r.get('Coverage') not in (None, 0, 2):
            continue
        a, b = clock.parse(r.get('StartTime')), clock.parse(r.get('EndTime'))
        if a and b and a <= now < b:
            return r
    return None

def levels(sid):
    return {int(r['Level']): r for r in gamedata.table('battlepass/levellist') if r.get('ID') == sid and 'Level' in r}

def ensure(ctx):
    """Switch the account to the open season (new season = fresh progress, premium track unlocked). Returns the row."""
    row = season()
    if not row:
        return None
    acc = ctx.account
    if acc.get_attr(GID, S_SEASON) != row['ID']:
        _set(ctx, S_SEASON, row['ID'])
        for sid in (S_EXP, S_DAILY, S_WEEKLY, S_OPENED, S_NORMAL, S_ADV):
            _set(ctx, sid, 0)
        ctx.dirty = True
    if acc.get_attr(GID, S_PASS) != PASS_PREMIUM:
        _set(ctx, S_PASS, PASS_PREMIUM); ctx.dirty = True
    return row

def add_exp(ctx, n):
    """Season exp from playing; nothing when no season is open."""
    n = int(n)
    if n <= 0 or not ensure(ctx):
        return 0
    _set(ctx, S_EXP, ctx.account.get_attr(GID, S_EXP) + n)
    ctx.dirty = True
    return n

def level(ctx, row):
    step = int(row.get('ExpStep') or 0)
    return ctx.account.get_attr(GID, S_EXP) // step if step > 0 else 0

@rpc('BattlePassLogic_ClientRefresh')
def client_refresh(ctx, a):
    ensure(ctx)
    return {}

@rpc('BattlePassLogic_FirstOpen')
def first_open(ctx, a):
    if ensure(ctx):
        _set(ctx, S_OPENED, 1); ctx.dirty = True
    return {}

@rpc('BattlePassLogic_GetPassAward')
def get_pass_award(ctx, a):
    """Every reached level not yet claimed, on both tracks; past the top level, one NormalBox/AdvanceBox per level."""
    row = ensure(ctx)
    if not row:
        return {'tbAwards': []}
    acc, lv, table = ctx.account, level(ctx, row), levels(row['ID'])
    top = max(table) if table else 0
    got = []
    for sid, col, box in ((S_NORMAL, 'NormalAward', 'NormalBox'), (S_ADV, 'AdvanceAward', 'AdvanceBox')):
        done = acc.get_attr(GID, sid)
        if lv <= done:
            continue
        for l in range(done + 1, min(lv, top) + 1):
            aw = table.get(l, {}).get(col) or []
            for r in ([aw] if aw and not isinstance(aw[0], list) else aw):     # one [g,d,p,l,n] or a list of them
                if isinstance(r, list) and len(r) >= 5 and rewards.grant(ctx, r[:4], r[4]):
                    got.append(r[:5])
        extra = lv - max(done, top)
        b = row.get(box) or []
        if extra > 0 and len(b) >= 4 and rewards.grant(ctx, b[:4], (b[4] if len(b) > 4 else 1) * extra):
            got.append([*b[:4], (b[4] if len(b) > 4 else 1) * extra])
        _set(ctx, sid, lv)
    ctx.dirty = True
    return {'tbAwards': got}

@rpc('BattlePassLogic_QuickGetReward')
def quick_get_reward(ctx, a):
    """Pass missions (activity quests listed in the season's Daily/Weekly/Normal): their rewards (pass exp...).
    tbIdList entries are [mission type, quest id] pairs (one mission or the quick claim) or plain ids."""
    ensure(ctx)
    from . import quests
    ids = [i[-1] if isinstance(i, list) and i else i for i in (a or {}).get('tbIdList') or []]
    return {'tbAwards': quests.claim_quests(ctx, [i for i in ids if not isinstance(i, list)])}

@rpc('BattlePassLogic_BuyLevel')
def buy_level(ctx, a):
    """Levels bought with the season's price (Money = [money type, amount per level]; type 2 = Gold)."""
    row = ensure(ctx)
    n = int((a or {}).get('nLevel') or 0)
    price = row.get('Money') or [] if row else []
    if not row or n <= 0 or len(price) < 2:
        return {'sErr': 'tip.BattlePass_Level_Error'}
    top = max(levels(row['ID']) or [0])
    n = min(n, max(0, top - level(ctx, row)))
    sid, cost = int(price[0]) * 2 + 1, int(price[1]) * n
    have = ctx.account.get_attr(rewards.CURRENCY_GROUP, sid)
    if n <= 0 or have < cost:
        return {'sErr': 'tip.not_enough_money'}
    ctx.account.set_attr(rewards.CURRENCY_GROUP, sid, have - cost); ctx.sync.attr(rewards.CURRENCY_GROUP, sid, have - cost)
    _set(ctx, S_EXP, ctx.account.get_attr(GID, S_EXP) + n * int(row.get('ExpStep') or 0))
    ctx.dirty = True
    return {}

# the co-op passes (OnlineCombine / OnlineAssaultOps) have no season offline: answer so their screens don't wait
for _n in ('OnlineCombineBattlePass_ClientRefresh', 'OnlineAssaultOpsBattlePass_ClientRefresh'):
    HANDLERS[_n] = lambda ctx, a: {}
