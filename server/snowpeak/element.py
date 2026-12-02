"""Element tower (event 3, "Chaotic Reef"): client DLC/Element/ElementLogic.lua, ElementLevel.lua, UMG/DungeonsElement.
Tables dlc/element/*: activities (period, Level = [[type, [level ids]]...], TicketDaily/TicketMax, DrawDaily/DrawMax,
HarvestDaily, HarvestReward), level (stages: Condition, FirstDropID/BaseDropID, PearlReward), goods (shop nodes:
Origin = unlocked from the start, LinkNode = unlocked by buying one of these, NeedCash [[cash, n]], Goods), draw
(lottery: RewardType 1 trial character / 2 buff, Probability), pearlreward (harvest rewards unlocked by UnlockLevelId).
Attribute group 33: 1 open period, 3 harvests left today, 5 (Snowpeak) day of the last daily refill. String attributes
53: 1 drawn lottery ids, 2 bought goods ids (JSON lists). Stage tickets are cash 23, lottery tickets cash 24: each day
adds TicketDaily / DrawDaily up to TicketMax / DrawMax. Stage progress uses the normal stage attributes
(handlers.chapter_settle: groups 21/22); a cleared stage costs one ticket when there is one."""
import json, random
from . import clock, gamedata, rewards
from .features import open_row
from .handlers import rpc, chapter_settle

GID, STR = 33, 53
S_ACT, S_HARVEST, S_DAY = 1, 3, 5
STR_DRAWN, STR_BOUGHT = 1, 2
TICKET, DRAW = 23, 24
DAY = 86400

def _t(name):
    return gamedata.table(f'dlc/element/{name}')

def level(lid):
    return gamedata.by_id('dlc/element/level').get(int(lid or 0))

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    if _get(ctx, sid) != int(v):
        ctx.account.set_attr(GID, sid, int(v)); ctx.sync.attr(GID, sid, int(v)); ctx.dirty = True

def _list(ctx, sid):
    try:
        v = json.loads(ctx.account.get_str_attr(STR, sid) or '[]')
    except ValueError:
        v = []
    return v if isinstance(v, list) else []

def _save_list(ctx, sid, v):
    s = json.dumps(v, separators=(',', ':'))
    ctx.account.set_str_attr(STR, sid, s); ctx.sync.str_attr(STR, sid, s); ctx.dirty = True

def cash(ctx, cid):
    return ctx.account.get_attr(rewards.CURRENCY_GROUP, cid * 2 + 1)

def set_cash(ctx, cid, v):
    v = max(0, int(v))
    ctx.account.set_attr(rewards.CURRENCY_GROUP, cid * 2 + 1, v); ctx.sync.attr(rewards.CURRENCY_GROUP, cid * 2 + 1, v)
    ctx.dirty = True

def period():
    return open_row('dlc/element/activities', 'StartTime', 'EndTime')

def refresh(ctx):
    """The open period, with today's tickets, lottery tickets and harvests handed out once a day."""
    row = period()
    if not row:
        return None
    _set(ctx, S_ACT, row['ID'])
    today = (clock.now() - 4 * 3600) // DAY
    if _get(ctx, S_DAY) != today:
        _set(ctx, S_DAY, today)
        set_cash(ctx, TICKET, min(int(row.get('TicketMax') or 0), cash(ctx, TICKET) + int(row.get('TicketDaily') or 0)))
        set_cash(ctx, DRAW, min(int(row.get('DrawMax') or 0), cash(ctx, DRAW) + int(row.get('DrawDaily') or 0)))
        _set(ctx, S_HARVEST, int(row.get('HarvestDaily') or 0))
    return row

@rpc('ElementLogic_CheckOpenAct')
def check_open(ctx, a):
    row = refresh(ctx)
    if not row:
        return {'bOpen': False}
    return {'bOpen': True, 'nID': row['ID'], 'nStartTime': clock.parse(row.get('StartTime')),
            'nEndTime': clock.parse(row.get('EndTime'))}

@rpc('ElementLogic_EnterLevel')
def enter(ctx, a):
    a = a or {}
    lv = level(a.get('nID'))
    if not lv or not refresh(ctx):
        return {'sErr': 'tip.not_open'}
    seed = random.randint(1, 99999)
    ctx.session['level'] = {'kind': 'element', 'id': lv['ID'], 'seed': seed, 'mult': 1, 'free': True,
                            'team': a.get('nTeamID')}
    return {'nSeed': seed}

@rpc('ElementLogic_LevelSettlement')
def settle(ctx, prm):
    pending = ctx.session.pop('level', None)
    out = chapter_settle(ctx, prm or {}, pending, level=level)
    if pending and cash(ctx, TICKET) > 0:
        set_cash(ctx, TICKET, cash(ctx, TICKET) - 1)
    return out

@rpc('ElementLogic_LevelFail')
def fail(ctx, a):
    ctx.session.pop('level', None)
    ctx.reply_api = False
    return None

@rpc('ElementLogic_BuyGoods')
def buy(ctx, a):
    gid = int((a or {}).get('nGoodsID') or 0)
    row = next((r for r in _t('goods') if r.get('ID') == gid), None)
    bought = _list(ctx, STR_BOUGHT)
    if not row or gid in bought:
        return {'sError': 'tip.BadParam'}
    if not row.get('Origin') and not any(n in bought for n in row.get('LinkNode') or []):
        return {'sError': 'tip.BadParam'}
    need = [c for c in row.get('NeedCash') or [] if isinstance(c, list) and len(c) > 1]
    if any(cash(ctx, int(c[0])) < int(c[1]) for c in need):
        return {'sError': 'ui.ElementWithoutCoin'}
    for c in need:
        set_cash(ctx, int(c[0]), cash(ctx, int(c[0])) - int(c[1]))
    g = row.get('Goods') or []
    if isinstance(g, list) and len(g) >= 5:
        rewards.grant(ctx, g[:4], g[4])
    _save_list(ctx, STR_BOUGHT, bought + [gid])
    return {'nGoodsID': gid}

@rpc('ElementLogic_Harvest')
def harvest(ctx, a):
    row = refresh(ctx)
    if not row or _get(ctx, S_HARVEST) <= 0:
        return {'sError': 'ui.ElementWithoutHarvest'}
    _set(ctx, S_HARVEST, _get(ctx, S_HARVEST) - 1)
    from .handlers import GID_PASS
    got = []
    items = [x for x in row.get('HarvestReward') or [] if isinstance(x, list) and len(x) >= 5]
    for p in _t('pearlreward'):
        if ctx.account.get_attr(GID_PASS, int(p.get('UnlockLevelId') or 0)) > 0 and isinstance(p.get('Item'), list):
            items.append(list(p['Item'][:4]) + [1])
    for x in items:
        if rewards.grant(ctx, x[:4], x[4]):
            got.append(list(x[:5]))
    return {'tbRewards': got}

@rpc('ElementLogic_LotteryDraw')
def draw(ctx, a):
    if not refresh(ctx) or cash(ctx, DRAW) <= 0:
        return {'sError': 'ui.ElementWithoutDraw'}
    drawn = _list(ctx, STR_DRAWN)
    pool = [r for r in _t('draw') if r.get('ID') and r['ID'] not in drawn]
    if not pool:
        return {'sError': 'ui.ElementWithoutDraw'}
    set_cash(ctx, DRAW, cash(ctx, DRAW) - 1)
    pick = random.choices(pool, weights=[max(1, int(r.get('Probability') or 0)) for r in pool])[0]
    _save_list(ctx, STR_DRAWN, drawn + [pick['ID']])
    return {'nDrawID': pick['ID']}
