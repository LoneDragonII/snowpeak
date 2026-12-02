"""Event 1 roguelike: client DLC/Rogue/Rogue.lua, Launch/Classes/RogueLogic.lua, UMG/DlcRogue.
Tables dlc/dlc1/rogue/*. String attributes 25: 1 BaseInfo {nMapID, nID (period), nCurNode, nAvaActTimes,
nUpperActTimes, nUsedActTimes, nRefreshTimes (this shop), nReviveTimes, nGoodsPriceBuff, nAwardBuff (feather bonus %
of the next fight), nRoundTimes, nDeadRoleNum, nDay (last action refill)}, 2 PathInfo {node: {nState 1 open / 2 done /
3 passed, nNodID, nSelectIndex}},
3 RoleInfo {"<card id>_P" / "<trial id>_T": {nCurHP %, nIsDead, nGot, RoleID}}, 4 buff ids, 5 formation
[{RoleID, nGot}] x3, 10 shop goods {node: [{nGoodsID, nBuyState}]}, 11 bought goods, 9998 shop node, 9999 time the
opening story was seen. Azure Feathers = cash 9 (item 4,1,6,1).
Periods rotate weekly over the open activities rows (each its own map and shop pool); a new period or a reset starts a
fresh run: StartMoney feathers, every owned character at full health, the run's tasks (activity quests in TaskList,
"within one round") back to zero. Moving costs one action point; each day of a period adds DAILY_ACTION points and
raises the cap by as much, up to MAX_ACTION (the official 40 a day, 280 a week).
Random-event effects: 1 heal all n%, 2 pay n, 3 lose a% health and gain b feathers, 4 gain buff, 6 fight a stage,
7 pay n for buff m. Rest options: 1 heal n%, 2 gain n feathers, 3 gain n random buffs."""
import json, random
from . import clock, gamedata, quests, rewards
from .handlers import rpc

GID = 25
BASE, PATH, ROLE, BUFF, FORM, GOODS, BOUGHT, VISIT, STORY = 1, 2, 3, 4, 5, 10, 11, 9998, 9999
MONEY = 9
DAILY_ACTION, MAX_ACTION = 40, 280
FIGHT, RANDOM, SHOP, REST = 1, 2, 3, 4
T_INCIDENT, T_WIN, T_BUFF, T_BUY, T_RANDOM, T_FEATHER, T_KILL, T_ACTION, T_REST, T_SHOP = 96, 84, 88, 95, 85, 3, 77, 83, 87, 86

def _t(name):
    return gamedata.table(f'dlc/dlc1/rogue/{name}')

def _sget(ctx, sid, default):
    try:
        v = json.loads(ctx.account.get_str_attr(GID, sid) or 'null')
    except ValueError:
        v = None
    return v if isinstance(v, type(default)) else default

def _sset(ctx, sid, v):
    s = v if isinstance(v, str) else json.dumps(v, separators=(',', ':'), ensure_ascii=False)
    if (ctx.account.get_str_attr(GID, sid) or '') != s:
        ctx.account.set_str_attr(GID, sid, s); ctx.sync.str_attr(GID, sid, s); ctx.dirty = True

def cash(ctx):
    return ctx.account.get_attr(rewards.CURRENCY_GROUP, MONEY * 2 + 1)

def set_cash(ctx, v):
    v = max(0, int(v))
    ctx.account.set_attr(rewards.CURRENCY_GROUP, MONEY * 2 + 1, v); ctx.sync.attr(rewards.CURRENCY_GROUP, MONEY * 2 + 1, v)
    ctx.dirty = True

def period():
    now = clock.now()
    rows = sorted((r for r in _t('activities') if r.get('ID') and clock.parse(r.get('StartTime')) and
                   clock.parse(r.get('StartTime')) <= now < clock.parse(r.get('EndTime'))), key=lambda r: r['ID'])
    if not rows:
        return None
    return rows[quests.period_keys(now)[1] // 7 % len(rows)]

def quest_ids():
    return {int(i) for r in _t('activities') for i in r.get('TaskList') or []}

def _node(map_id, nid):
    return next((r for r in _t('map1') if r.get('MapID') == map_id and r.get('ID') == nid), None)

def _task(ctx, qtype, n=1):
    if n <= 0:
        return
    rows = quests._quest()
    for i in sorted(quest_ids()):
        r = rows.get(i)
        if r and r.get('Type') == qtype:
            p, c = quests.get(ctx.account, quests.G_QUEST, i)
            if not c:
                quests._put(ctx, quests.G_QUEST, i, min(p + n, 2 ** 30), c)

def _gain(ctx, n):
    if n > 0:
        set_cash(ctx, cash(ctx) + n)
        _task(ctx, T_FEATHER, n)

def _owned_cards(ctx):
    return [it for it in ctx.account.p.get('Items', []) if it['Template'] & 0xffff == 1]

def _fill_roles(ctx, roles):
    for it in _owned_cards(ctx):
        t = it['Template']
        key = f"{it['Id']}_P"
        roles.setdefault(key, {'nCurHP': 100, 'nIsDead': 0, 'nGot': 1, 'RoleID': it['Id'], 'sKey': key,
                               'sGDPL': f"{t & 0xffff}-{t >> 16 & 0xffff}-{t >> 32 & 0xffff}-{t >> 48 & 0xffff}"})
    for v in roles.values():
        if str(v.get('RoleID', '')).isdigit():
            v['RoleID'] = int(v['RoleID'])
    return roles

def new_run(ctx, row):
    old = _sget(ctx, BASE, {})
    start = min((r['ID'] for r in _t('map1') if r.get('MapID') == row.get('MapID') and r.get('Node') == 0), default=10001)
    base = {'nMapID': int(row.get('MapID') or 0), 'nID': int(row['ID']), 'nCurNode': start,
            'nUsedActTimes': 0, 'nRefreshTimes': 0, 'nReviveTimes': 0, 'nGoodsPriceBuff': 100, 'nAwardBuff': 0,
            'nDeadRoleNum': 0, 'nRoundTimes': int(old.get('nRoundTimes') or 0) + 1}
    if old.get('nID') == base['nID']:
        base.update({k: old[k] for k in ('nAvaActTimes', 'nUpperActTimes', 'nDay') if k in old})
    else:
        base.update(nAvaActTimes=DAILY_ACTION, nUpperActTimes=DAILY_ACTION, nDay=quests.period_keys()[0])
    _sset(ctx, BASE, base)
    _sset(ctx, PATH, {str(base['nCurNode']): {'nState': 2, 'nNodID': base['nCurNode']}})
    _sset(ctx, ROLE, _fill_roles(ctx, {}))
    _sset(ctx, BUFF, [])
    _sset(ctx, FORM, [{'RoleID': 0, 'nGot': 1}] * 3)
    _sset(ctx, GOODS, {})
    _sset(ctx, BOUGHT, [])
    set_cash(ctx, int(row.get('StartMoney') or 0))
    for i in quest_ids():
        quests._put(ctx, quests.G_QUEST, i, 0, False)
    return base

def _base(ctx):
    row = period()
    if not row:
        return None
    base = _sget(ctx, BASE, {})
    if base.get('nID') != row['ID'] or not _node(base.get('nMapID'), base.get('nCurNode')):
        base = new_run(ctx, row)
    day = quests.period_keys()[0]
    if base.get('nDay') != day:
        days = max(1, day - int(base.get('nDay') or day - 1))
        up = min(MAX_ACTION, int(base.get('nUpperActTimes') or 0) + DAILY_ACTION * days)
        base.update(nDay=day, nUpperActTimes=up,
                    nAvaActTimes=min(up, int(base.get('nAvaActTimes') or 0) + DAILY_ACTION * days))
        _sset(ctx, BASE, base)
    return base

def _err(msg='tip.BadParam'):
    return {'sError': msg}

@rpc('RogueLogic_EnterRogue')
def enter(ctx, a):
    base = _base(ctx)
    if not base:
        return _err('tip.not_open')
    _sset(ctx, ROLE, _fill_roles(ctx, _sget(ctx, ROLE, {})))
    return {}

def daily(now=None):
    rnd = random.Random(quests.period_keys(now)[0] * 7919 + 25)
    roles = _t('role')
    main = [r for r in roles if r.get('Dynamic') == 1]
    extra = [r for r in roles if r.get('Dynamic') != 1]
    pick = rnd.sample(main, min(2, len(main))) + rnd.sample(extra, min(1, len(extra)))
    buffs = []
    for dyn in (3, 2, 1):
        pool = [b for b in _t('dayupbuff') if b.get('Dynamic') == dyn]
        if pool:
            buffs.append(rnd.choice(pool))
    return pick, buffs

@rpc('RogueLogic_FetchDailyBuff')
def fetch_daily(ctx, a):
    roles, buffs = daily()
    return {'tbDailyBuffRole': [{'nID': r['ID']} for r in roles], 'tbDailyBuff': [{'nID': b['Id']} for b in buffs]}

@rpc('RogueLogic_SetDailyRefreshFlag')
def daily_flag(ctx, a):
    _sset(ctx, 9997, '0')
    ctx.reply_api = False
    return None

@rpc('RogueLogic_ShowOpenStory')
def open_story(ctx, a):
    _sset(ctx, STORY, str(clock.now()))
    ctx.reply_api = False
    return None

@rpc('RogueLogic_ChangeFormation')
def change_formation(ctx, a):
    roles, form = _sget(ctx, ROLE, {}), []
    for x in ((a or {}).get('tbFormation') or [])[:3]:
        x = x if isinstance(x, list) else [0]
        rid, trial = int(x[0] or 0) if x else 0, bool(x[1]) if len(x) > 1 else False
        key = f"{rid}_{'T' if trial else 'P'}"
        if rid and key in roles and not roles[key].get('nIsDead'):
            form.append({'RoleID': rid, 'nGot': 0 if trial else 1})
        else:
            form.append({'RoleID': 0, 'nGot': 1})
    while len(form) < 3:
        form.append({'RoleID': 0, 'nGot': 1})
    _sset(ctx, FORM, form)
    return {}

def _path(ctx):
    return _sget(ctx, PATH, {})

def _state(path, nid):
    return int((path.get(str(nid)) or {}).get('nState') or 0)

def _goods_rows():
    return {r['ID']: r for r in _t('goods') if r.get('ID')}

def _roll_shop(ctx, base, node):
    act = next((r for r in _t('activities') if r.get('ID') == base.get('nID')), {})
    row = next((r for r in _t('shop') if r.get('Periods') == act.get('ShopID') and r.get('ID') == node.get('ShopID')), None)
    bought, roles, goods = set(_sget(ctx, BOUGHT, [])), _sget(ctx, ROLE, {}), _goods_rows()
    out = []
    for i in range(1, 7):
        pool = [g for g in (row or {}).get(f'Goods{i}') or [] if isinstance(g, list) and len(g) > 1 and g[0] in goods]
        pool = [g for g in pool if not (goods[g[0]].get('Only') and g[0] in bought)
                and not (goods[g[0]].get('Type') == 3 and f"{goods[g[0]].get('TrialID')}_T" in roles)
                and g[0] not in [x['nGoodsID'] for x in out]]
        if pool:
            gid = random.choices([g[0] for g in pool], weights=[max(1, int(g[1])) for g in pool])[0]
            out.append({'nGoodsID': gid, 'nBuyState': 0})
    shops = _sget(ctx, GOODS, {})
    shops[str(node['ID'])] = out
    _sset(ctx, GOODS, shops)

@rpc('RogueLogic_ClientMoveNext')
def move_next(ctx, a):
    base = _base(ctx)
    nid = int((a or {}).get('nID') or 0)
    if not base:
        return _err('tip.not_open')
    path, cur = _path(ctx), _node(base['nMapID'], base['nCurNode'])
    node = _node(base['nMapID'], nid)
    if not cur or not node or nid not in (cur.get('Next') or []):
        return _err('rogue.TxtNodeNoSl')
    if _state(path, cur['ID']) < 2 and cur.get('Node') != SHOP:
        return _err('rogue.TxtNoMove')
    if int(base.get('nAvaActTimes') or 0) <= 0:
        return _err('rogue.TxtNotMovePoint')
    path[str(cur['ID'])] = dict(path.get(str(cur['ID'])) or {}, nState=3)
    path[str(nid)] = {'nState': 1, 'nNodID': nid}
    base.update(nCurNode=nid, nAvaActTimes=int(base['nAvaActTimes']) - 1, nUsedActTimes=int(base.get('nUsedActTimes') or 0) + 1)
    if node.get('Node') == SHOP:
        base['nRefreshTimes'] = 0
        _roll_shop(ctx, base, node)
    _sset(ctx, PATH, path)
    _sset(ctx, BASE, base)
    _task(ctx, T_ACTION)
    return {}

def _done(ctx, base, path, node, select=None):
    st = {'nState': 2, 'nNodID': node['ID']}
    if select:
        st['nSelectIndex'] = int(select)
    path[str(node['ID'])] = st
    _sset(ctx, PATH, path)
    _sset(ctx, BASE, base)
    _task(ctx, T_INCIDENT)

def _add_buff(ctx, bid):
    row = next((b for b in _t('buff') if b.get('ID') == bid), None)
    if not row:
        return False
    buffs = _sget(ctx, BUFF, [])
    if row.get('Count') and buffs.count(bid) >= int(row['Count']):
        return False
    buffs.append(bid)
    _sset(ctx, BUFF, buffs)
    _task(ctx, T_BUFF)
    return True

def _random_buffs(ctx, n):
    buffs = _sget(ctx, BUFF, [])
    for _ in range(int(n)):
        pool = [b['ID'] for b in _t('buff') if b.get('ID', 0) < 5000 and b.get('Type') == 1
                and buffs.count(b['ID']) < int(b.get('Count') or 1)]
        if not pool:
            break
        bid = random.choice(pool)
        _add_buff(ctx, bid)
        buffs.append(bid)

def _heal(ctx, pct, lose=False):
    roles = _sget(ctx, ROLE, {})
    for r in roles.values():
        if r.get('nIsDead'):
            continue
        hp = float(r.get('nCurHP', 100))
        r['nCurHP'] = max(1, hp - pct) if lose else min(100, hp + pct)
    _sset(ctx, ROLE, roles)

def _effect(ctx, eff):
    if not isinstance(eff, list) or not eff:
        return None
    kind = eff[0]
    if kind == 1 and len(eff) > 1:
        _heal(ctx, int(eff[1]))
    elif kind == 2 and len(eff) > 1:
        if cash(ctx) < int(eff[1]):
            return 'rogue.TxtMoneyWarn'
        set_cash(ctx, cash(ctx) - int(eff[1]))
    elif kind == 3 and len(eff) > 2:
        _heal(ctx, int(eff[1]), lose=True)
        _gain(ctx, int(eff[2]))
    elif kind == 4 and len(eff) > 1:
        _add_buff(ctx, int(eff[1]))
    elif kind == 7 and len(eff) > 2:
        if cash(ctx) < int(eff[1]):
            return 'rogue.TxtMoneyWarn'
        set_cash(ctx, cash(ctx) - int(eff[1]))
        _add_buff(ctx, int(eff[2]))
    return None

def _buy(ctx, base, node, gid):
    shops = _sget(ctx, GOODS, {})
    lst = shops.get(str(node['ID'])) or []
    slot = next((g for g in lst if g.get('nGoodsID') == gid), None)
    row = _goods_rows().get(gid)
    if not slot or not row or slot.get('nBuyState'):
        return 'tip.Mall_Limit_Buy'
    price = int(base.get('nGoodsPriceBuff') or 100) * int(row.get('Price') or 0) // 100
    if cash(ctx) < price:
        return 'tip.gold_not_enough'
    kind = row.get('Type')
    if kind == 4 and int(base.get('nAvaActTimes') or 0) >= int(base.get('nUpperActTimes') or DAILY_ACTION):
        return 'rogue.TxtRunMost'
    set_cash(ctx, cash(ctx) - price)
    if kind == 3 and row.get('TrialID'):
        roles = _sget(ctx, ROLE, {})
        roles[f"{row['TrialID']}_T"] = {'nCurHP': 100, 'nIsDead': 0, 'nGot': 0, 'RoleID': int(row['TrialID'])}
        _sset(ctx, ROLE, roles)
    elif kind == 4:
        base['nAvaActTimes'] = int(base.get('nAvaActTimes') or 0) + 1
        _sset(ctx, BASE, base)
    elif kind == 2:
        base['nAwardBuff'] = int(base.get('nAwardBuff') or 0) + int(row.get('Percent') or 0)
        _sset(ctx, BASE, base)
    bought = _sget(ctx, BOUGHT, [])
    bought.append(gid)
    _sset(ctx, BOUGHT, bought)
    if row.get('Only') != 0:
        slot['nBuyState'] = 1
        _sset(ctx, GOODS, shops)
    _task(ctx, T_BUY)
    return None

def _seed(ctx, nid, level):
    seed = random.randint(1, 999999)
    ctx.session['dlcrogue'] = {'node': nid, 'level': level, 'seed': seed}
    return [{'nSeed': seed}]

@rpc('RogueLogic_FinishNode')
def finish_node(ctx, a):
    a = a or {}
    base = _base(ctx)
    if not base:
        return _err('tip.not_open')
    nid, kind = int(a.get('nID') or 0), int(a.get('nType') or 0)
    node, path = _node(base['nMapID'], nid), _path(ctx)
    if not node:
        return _err()
    if node.get('Node') == 0:
        cur = _node(base['nMapID'], base['nCurNode'])
        if not cur or nid not in (cur.get('Next') or []) or _state(path, cur['ID']) < 2:
            return _err('rogue.TxtNoMove')
        path[str(cur['ID'])] = dict(path.get(str(cur['ID'])) or {}, nState=3)
        base['nCurNode'] = nid
        _done(ctx, base, path, node)
        return []
    if base['nCurNode'] != nid or _state(path, nid) != 1:
        return _err('rogue.TxtNodeOver')
    if a.get('nState') == 1:
        return _seed(ctx, nid, int(a.get('nLevelID') or node.get('LevelID') or 0))
    if kind == SHOP:
        if a.get('nGoodsID'):
            e = _buy(ctx, base, node, int(a['nGoodsID']))
            return _err(e) if e else []
        _done(ctx, base, path, node)
        _task(ctx, T_SHOP)
        return []
    if kind == RANDOM:
        idx = int(a.get('nSelectIndex') or 1)
        r = next((x for x in _t('random') if x.get('ID') == node.get('RandomID')), {})
        eff = r.get(f'Effect{idx}')
        if isinstance(eff, list) and eff and eff[0] == 6:
            return _err('rogue.TxtNodeNoSl')
        e = _effect(ctx, eff)
        if e:
            return _err(e)
        _done(ctx, base, path, node, idx)
        _task(ctx, T_RANDOM)
        return []
    if kind == REST:
        idx = int(a.get('nSelectIndex') or 1)
        opts = node.get('RestOption') or []
        opt = opts[idx - 1] if 0 < idx <= len(opts) else None
        if isinstance(opt, list) and len(opt) > 1:
            if opt[0] == 1:
                _heal(ctx, int(opt[1]))
            elif opt[0] == 2:
                _gain(ctx, int(opt[1]))
            elif opt[0] == 3:
                _random_buffs(ctx, int(opt[1]))
        _done(ctx, base, path, node, idx)
        _task(ctx, T_REST)
        return []
    return _err()

def _hp_list(tb):
    if isinstance(tb, dict):
        return {int(k): v for k, v in tb.items() if str(k).isdigit()}
    if isinstance(tb, list):
        return {i + 1: v for i, v in enumerate(tb)}
    return {}

def _bonus(ctx, base):
    pct = int(base.get('nAwardBuff') or 0)
    roles, buffs = daily()
    form = _sget(ctx, FORM, [])
    cards = {f['RoleID']: ctx.account.item(f['RoleID']) for f in form if f.get('nGot') and f.get('RoleID')}
    temps = {it['Template'] for it in cards.values() if it}
    from .account import pack_gdpl
    n = sum(1 for r in roles if pack_gdpl(*r['GDPL'][:4]) in temps)
    for b in buffs:
        if b.get('Type') == 2 and n >= int(b.get('Lv') or 0):
            pct += int(b.get('Percent') or 0)
    return pct

@rpc('Rogue_LevelSettlement')
def settle(ctx, a):
    a = a or {}
    pending = ctx.session.pop('dlcrogue', None)
    base = _base(ctx)
    if not base:
        return _err('tip.not_open')
    nid = int(a.get('nID') or 0)
    node, path = _node(base['nMapID'], nid), _path(ctx)
    if not node or base['nCurNode'] != nid or _state(path, nid) != 1:
        return _err('rogue.TxtNodeOver')
    if a.get('nState') != 2:
        return []
    if pending and pending.get('node') != nid:
        return _err()
    level = int(a.get('nLevelID') or node.get('LevelID') or 0)
    lv = next((r for r in _t('level') if r.get('ID') == level), {})
    roles, form = _sget(ctx, ROLE, {}), _sget(ctx, FORM, [])
    for i, hp in _hp_list(a.get('tbHP')).items():
        if hp is None:
            continue
        f = form[i - 1] if 0 < i <= len(form) else None
        key = f and f.get('RoleID') and f"{f['RoleID']}_{'P' if f.get('nGot') else 'T'}"
        if key and key in roles:
            hp = max(0.0, min(100.0, float(hp or 0)))
            roles[key]['nCurHP'] = hp
            roles[key]['nIsDead'] = 0 if hp > 0 else 1
    _sset(ctx, ROLE, roles)
    pct, got = _bonus(ctx, base), []
    for x in lv.get('BaseDropID') or []:
        if isinstance(x, list) and len(x) >= 5:
            n = int(x[4]) * (100 + pct) // 100
            if tuple(x[:4]) == (4, 1, 6, 1):
                _gain(ctx, n)
            elif not rewards.grant(ctx, x[:4], n):
                continue
            got.append(list(x[:4]) + [n])
    base['nAwardBuff'] = 0
    base['nDeadRoleNum'] = sum(1 for r in roles.values() if r.get('nIsDead'))
    _done(ctx, base, path, node, a.get('nSelectIndex') if node.get('Node') == RANDOM else None)
    _task(ctx, T_WIN)
    kills = a.get('tbKill') or {}
    _task(ctx, T_KILL, sum(int(v or 0) for v in (kills.values() if isinstance(kills, dict) else kills) if str(v).isdigit()))
    return [{'Awards': got}]

@rpc('RogueLogic_ReviveRole')
def revive(ctx, a):
    a = a or {}
    base = _base(ctx)
    if not base:
        return _err('tip.not_open')
    roles, key = _sget(ctx, ROLE, {}), str(a.get('sRoleKey') or '')
    if key not in roles or not roles[key].get('nIsDead'):
        return _err()
    act = next((r for r in _t('activities') if r.get('ID') == base.get('nID')), {})
    prices = act.get('Price') or [0]
    price = int(prices[min(int(base.get('nReviveTimes') or 0), len(prices) - 1)])
    if cash(ctx) < price:
        return _err('rogue.TxtMoneyWarn')
    set_cash(ctx, cash(ctx) - price)
    roles[key].update(nIsDead=0, nCurHP=100)
    base['nReviveTimes'] = int(base.get('nReviveTimes') or 0) + 1
    base['nDeadRoleNum'] = sum(1 for r in roles.values() if r.get('nIsDead'))
    _sset(ctx, ROLE, roles)
    _sset(ctx, BASE, base)
    return {}

@rpc('RogueLogic_RefreshShopGoods')
def refresh_shop(ctx, a):
    base = _base(ctx)
    nid = int((a or {}).get('nNodeID') or 0)
    node = base and _node(base['nMapID'], nid)
    if not node or base['nCurNode'] != nid or node.get('Node') != SHOP:
        return _err()
    act = next((r for r in _t('activities') if r.get('ID') == base.get('nID')), {})
    prices = act.get('Refresh') or [0]
    price = int(prices[min(int(base.get('nRefreshTimes') or 0), len(prices) - 1)])
    if cash(ctx) < price:
        return _err('rogue.TxtMoneyWarn')
    set_cash(ctx, cash(ctx) - price)
    base['nRefreshTimes'] = int(base.get('nRefreshTimes') or 0) + 1
    _sset(ctx, BASE, base)
    _roll_shop(ctx, base, node)
    return {}

@rpc('RogueLogic_VisitShop')
def visit_shop(ctx, a):
    _sset(ctx, VISIT, str(int((a or {}).get('nNodeID') or 0)))
    return {}

@rpc('RogueLogic_ResetRogue')
def reset(ctx, a):
    row = period()
    if row:
        new_run(ctx, row)
        _base(ctx)
    return {}

@rpc('RogueLogic_QuickGetReward')
def quick_reward(ctx, a):
    rows, got, ids = quests._quest(), [], quest_ids()
    for i in (a or {}).get('tbIdList') or []:
        i = int(i)
        if i in ids and i in rows:
            got += quests._claim(ctx, quests.G_QUEST, i, rows[i]) or []
    return {'tbAwards': got}
