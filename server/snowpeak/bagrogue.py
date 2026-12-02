"""BagRogue (event 28 "backpack" roguelike): client DLC/BagRogue/BagRogue.lua, UMG/Backpack. The server rolls everything.
Attribute group 142: 1 period, 2 runs started (low 16) | successful runs (high 16), 3 bag grids, 4 current map, 5 last
item unique, 6 current node, 7 items off the grid, 8 first enter, 9-11 trial cards, 13 award re-rolls left, 15 ending
bits, 16 chosen storage items (6 bits each), 17 crafts / 18 reforges at this node, 19 template of the item taken out,
21-30 item riki bits, 31 + 3 * (unique - 1) bag items (unique << 16 | template, then 4 affixes as 16-bit halves),
401+ storage items (same layout), 501+ relics, 550+ relic riki bits.
String attributes 61: 1 nodes {N<id>: {T type, D data, C done, P picking, JA affixes, S sold bits / item saved,
R shop re-rolls, CD / CJA craft choices}}, 2 bag layout {A<unique>: [grid, facing]}, 3 rewards of finished maps,
5 colosseum record, 10 story branch choices (server only).
Coins: store coin cash 41 (InitialCoin), keys cash 51 (KeyItem), map node rewards item 4,1,25,2 = cash 42."""
import json, random
from . import gamedata, rewards
from .handlers import rpc
from .features import open_row

GID, STR = 142, 61
S_ACT, S_RUNS, S_GRIDS, S_MAP, S_UNIQUE, S_NODE, S_STOCK, S_FIRST = 1, 2, 3, 4, 5, 6, 7, 8
S_TRIAL, S_REROLL, S_ENDING, S_CHOSEN, S_CRAFT, S_REFORGE, S_SAVED = 9, 13, 15, 16, 17, 18, 19
RIKI, BAG, STORE_BASE, RELIC, RELIC_RIKI = 21, 31, 401, 501, 550
MAX_ITEMS, MAX_STORE, MAX_RELIC = 100, 30, 3
STR_NODES, STR_LAYOUT, STR_MAP_REWARD, STR_RECORD, STR_BRANCH = 1, 2, 3, 5, 10
FIGHT, ADVENTURE, SHOP, RANDOM, BOSS, ENDING = 1, 2, 3, 4, 5, 6

def _t(name):
    return gamedata.table(f'dlc/bag_rogue/{name}')

def _get(ctx, sid):
    return ctx.account.get_attr(GID, sid)

def _set(ctx, sid, v):
    v = int(v) & 0xffffffff
    if _get(ctx, sid) != v:
        ctx.account.set_attr(GID, sid, v); ctx.sync.attr(GID, sid, v); ctx.dirty = True

def _sget(ctx, sid, default):
    try:
        v = json.loads(ctx.account.get_str_attr(STR, sid) or 'null')
    except ValueError:
        v = None
    return v if isinstance(v, type(default)) and v else default

def _sset(ctx, sid, v):
    s = json.dumps(v, separators=(',', ':')) if v else ''
    if (ctx.account.get_str_attr(STR, sid) or '') != s:
        ctx.account.set_str_attr(STR, sid, s); ctx.sync.str_attr(STR, sid, s); ctx.dirty = True

def cash(ctx, cid):
    return ctx.account.get_attr(rewards.CURRENCY_GROUP, int(cid) * 2 + 1)

def set_cash(ctx, cid, v):
    sid = int(cid) * 2 + 1
    ctx.account.set_attr(rewards.CURRENCY_GROUP, sid, max(0, int(v))); ctx.sync.attr(rewards.CURRENCY_GROUP, sid, max(0, int(v)))
    ctx.dirty = True

def period():
    return open_row('dlc/bag_rogue/timelist', 'StartTime', 'EndTime')

def conf(ctx):
    a = _get(ctx, S_ACT)
    return next((r for r in _t('timelist') if r.get('Id') == a), None) or period() or {}

def quest_lists():
    r = period() or {}
    return set(r.get('Daily') or []), set(r.get('Weekly') or []), set(r.get('Normal') or [])

def coin_id(ctx):
    return int((conf(ctx).get('InitialCoin') or [41])[0])

def key_id(ctx):
    return int((conf(ctx).get('KeyItem') or [51])[0])

def _weighted(rows, key='Weight'):
    rows = [r for r in rows if int(r.get(key) or 0) > 0] or list(rows)
    if not rows:
        return None
    return random.choices(rows, weights=[max(1, int(r.get(key) or 0)) for r in rows])[0]

def node_cfg(mid, nid):
    return next((r for r in _t('mapnode') if r.get('Id') == mid and r.get('NodeId') == nid), None)

def map_nodes(mid):
    return [r for r in _t('mapnode') if r.get('Id') == mid]

def jigsaw(tp):
    return next((r for r in _t('jigsaw') if r.get('ID') == tp), None)

def roll_affixes(tp):
    j, out = jigsaw(tp) or {}, []
    for rule in (j.get('AffixRule') or [])[:4]:
        if not isinstance(rule, list) or len(rule) < 2:
            continue
        lo, hi = (list(rule[1]) + [1, 1])[:2] if isinstance(rule[1], list) else (1, 1)
        cand = [r for r in _t('affixgroup') if r.get('GroupID') == rule[0] and lo <= int(r.get('Level') or 1) <= hi
                and r.get('AffixID') not in out]
        pick = _weighted(cand)
        if pick:
            out.append(int(pick['AffixID']))
    return out

def roll_jigsaw(qlo, qhi, exclude=()):
    cand = [r for r in _t('jigsaw') if qlo <= int(r.get('Quality') or 0) <= qhi and r.get('ID') not in exclude]
    pick = _weighted(cand)
    return int(pick['ID']) if pick else 0

def _quality_range(q):
    if isinstance(q, list) and q:
        return int(q[0]), int(q[-1])
    return (int(q or 1),) * 2

def _choices(n, qlo, qhi):
    ids, ja = [], {}
    for i in range(n):
        tp = roll_jigsaw(qlo, qhi, ids)
        if tp:
            ids.append(tp)
            ja[f'J{len(ids)}'] = roll_affixes(tp)
    return ids, ja

def _unlocked_relics(ctx):
    c, n = conf(ctx), _get(ctx, S_RUNS) >> 16
    ids = set()
    for i, grp in enumerate(c.get('RelicUnlock') or []):
        if i <= n:
            ids |= {int(x) for x in grp}
    return ids

def _relic_choices(ctx, n):
    have = {tp for _, tp in relics(ctx)}
    ok = _unlocked_relics(ctx)
    pool = [r for r in _t('relic') if r.get('ID') not in have and (not ok or r.get('ID') in ok)]
    out = []
    for _ in range(n):
        pick = _weighted([r for r in pool if r['ID'] not in out])
        if pick:
            out.append(int(pick['ID']))
    return out

def _pack(ctx, base, u, tp, aff):
    i = base + (u - 1) * 3
    aff = (list(aff or []) + [0, 0, 0, 0])[:4]
    _set(ctx, i, u << 16 | tp)
    _set(ctx, i + 1, aff[0] << 16 | aff[1])
    _set(ctx, i + 2, aff[2] << 16 | aff[3])

def _unpack(ctx, base, u):
    i = base + (u - 1) * 3
    v = _get(ctx, i)
    if not v >> 16 or not v & 0xffff:
        return None
    a, b = _get(ctx, i + 1), _get(ctx, i + 2)
    return v & 0xffff, [x for x in (a >> 16, a & 0xffff, b >> 16, b & 0xffff) if x]

def _clear(ctx, base, u):
    for k in range(3):
        _set(ctx, base + (u - 1) * 3 + k, 0)

def items(ctx):
    return [(u,) + it for u in range(1, MAX_ITEMS + 1) for it in [_unpack(ctx, BAG, u)] if it]

def stored(ctx):
    return [(u,) + it for u in range(1, MAX_STORE + 1) for it in [_unpack(ctx, STORE_BASE, u)] if it]

def relics(ctx):
    out = []
    for u in range(1, MAX_RELIC + 1):
        v = _get(ctx, RELIC + (u - 1) * 3)
        if v >> 16 and v & 0xffff:
            out.append((u, v & 0xffff))
    return out

def _riki(ctx, base, rid):
    if rid:
        sid, bit = base + rid // 30, rid % 30
        _set(ctx, sid, _get(ctx, sid) | 1 << bit)

def add_item(ctx, tp, aff=None):
    used = {u for u, _, _ in items(ctx)}
    u = next((i for i in range(1, MAX_ITEMS + 1) if i not in used), 0)
    if not u or not jigsaw(tp):
        return 0
    _pack(ctx, BAG, u, tp, roll_affixes(tp) if aff is None else aff)
    _set(ctx, S_UNIQUE, max(_get(ctx, S_UNIQUE), u))
    _riki(ctx, RIKI, int(jigsaw(tp).get('RikiId') or 0))
    _restock(ctx)
    return u

def remove_item(ctx, u):
    _clear(ctx, BAG, u)
    lay = _sget(ctx, STR_LAYOUT, {})
    if lay.pop(f'A{u}', None) is not None:
        _sset(ctx, STR_LAYOUT, lay)
    _restock(ctx)

def _restock(ctx):
    lay = _sget(ctx, STR_LAYOUT, {})
    _set(ctx, S_STOCK, sum(1 for u, _, _ in items(ctx) if f'A{u}' not in lay))

def add_relic(ctx, tp):
    have = relics(ctx)
    u = next((i for i in range(1, MAX_RELIC + 1) if i not in {x for x, _ in have}), 0)
    r = next((x for x in _t('relic') if x.get('ID') == tp), None)
    if not u or not r:
        return 0
    _set(ctx, RELIC + (u - 1) * 3, u << 16 | tp)
    _riki(ctx, RELIC_RIKI, int(r.get('RikiId') or 0))
    return u

def nodes(ctx):
    return _sget(ctx, STR_NODES, {})

def _save_nodes(ctx, n):
    _sset(ctx, STR_NODES, n)

def _cur(ctx):
    n = nodes(ctx)
    return n, n.get(f'N{_get(ctx, S_NODE)}'), node_cfg(_get(ctx, S_MAP), _get(ctx, S_NODE))

def _level(group):
    rows = [r for r in _t('level') if r.get('GroupId') == group]
    return int(random.choice(rows)['ID']) if rows else 0

def _story(ctx):
    br = _sget(ctx, STR_BRANCH, [])
    if not br:
        return 0
    flag = [br[0], br[-1]] if len(br) > 1 else [br[0], br[0]]
    s = next((r for r in _t('story') if r.get('Flag') == flag), None)
    return int(s['Id']) if s else int(next((r['Id'] for r in _t('story') if (r.get('Flag') or [0])[0] == br[0]), 1))

def _adventure(ctx, cfg):
    groups, d, ja = list(cfg.get('AdventureGroupId') or []), [], {}
    n = int(cfg.get('AdventureOptionNum') or len(groups))
    used = set()
    for i in range(n):
        g = groups[i] if i < len(groups) else (groups[-1] if groups else 0)
        pick = _weighted([r for r in _t('adventure') if r.get('GroupId') == g and r['Id'] not in used])
        if not pick:
            continue
        used.add(pick['Id'])
        opt, tp = pick.get('Option') or [], 0
        if pick.get('OptionType') in (1, 6) and opt:
            lo, hi = _quality_range(opt[0] if pick['OptionType'] == 6 else opt)
            tp = roll_jigsaw(lo, hi)
            ja[f'J{len(d) + 1}'] = roll_affixes(tp)
        d.append([int(pick['Id']), tp] if tp else [int(pick['Id'])])
    return d, ja

def _shop(ctx, cfg):
    st = next((r for r in _t('store') if r.get('Id') == cfg.get('StoreId')), {})
    grp = st.get('JigsawGroup') or [1, 2]
    ids, ja = _choices(int(st.get('Column') or 3), *_quality_range(grp))
    return {'T': SHOP, 'D': ids, 'JA': ja, 'S': 0, 'R': 0, 'C': 1}

def _make_node(ctx, cfg, t=None):
    t = t or int(cfg.get('EventType') or 0)
    if t == RANDOM:
        ev = cfg.get('RandomEventWeight') or [[FIGHT, 0, 1]]
        t = int(random.choices(ev, weights=[max(1, int(e[2] if len(e) > 2 else 1)) for e in ev])[0][0])
        return _make_node(ctx, cfg, t)
    if t == FIGHT:
        return {'T': FIGHT, 'D': [_level(int(cfg.get('LevelGroup') or 0))], 'C': 0}
    if t == ADVENTURE:
        d, ja = _adventure(ctx, cfg)
        return {'T': ADVENTURE, 'D': d, 'JA': ja, 'C': 0}
    if t == SHOP:
        return _shop(ctx, cfg)
    if t == BOSS:
        return {'T': BOSS, 'D': [_story(ctx)], 'C': 0}
    if t == ENDING:
        return {'T': ENDING, 'D': [_story(ctx), _level(int(cfg.get('LevelGroup') or 0))], 'S': 0 if items(ctx) else 1, 'C': 1}
    return {'T': t, 'D': [], 'C': 1}

@rpc('BagRogue_CheckOpenAct')
def check_open(ctx, a):
    from . import clock
    r = period()
    if not r:
        return {'bOpen': False}
    _set(ctx, S_ACT, int(r['Id']))
    return {'bOpen': True, 'nId': r['Id'], 'nStartTime': clock.parse(r.get('StartTime')), 'nEndTime': clock.parse(r.get('EndTime'))}

@rpc('BagRogue_FirstEnter')
def first_enter(ctx, a):
    first = not _get(ctx, S_FIRST)
    _set(ctx, S_FIRST, 1)
    return {'bSet': first}

@rpc('BagRogue_SaveTrialCard')
def save_trial(ctx, a):
    for i, v in enumerate(((a or {}).get('tbTrial') or [])[:3]):
        _set(ctx, S_TRIAL + i, int(v or 0))
    return {}

def _reset_run(ctx):
    for u, _, _ in items(ctx):
        _clear(ctx, BAG, u)
    for u, _ in relics(ctx):
        _set(ctx, RELIC + (u - 1) * 3, 0)
    for s in (S_MAP, S_NODE, S_STOCK, S_CRAFT, S_REFORGE, S_UNIQUE):
        _set(ctx, s, 0)
    for s in (STR_NODES, STR_LAYOUT, STR_MAP_REWARD, STR_BRANCH):
        _sset(ctx, s, None)

@rpc('BagRogue_CheckNewMapNode')
def new_map(ctx, a):
    c = conf(ctx)
    if _get(ctx, S_MAP) or not c.get('MapID'):
        return {}
    _reset_run(ctx)
    _set(ctx, S_SAVED, 0)
    _set(ctx, S_MAP, int(random.choice(c['MapID'])))
    _set(ctx, S_GRIDS, int(c.get('BagVolume') or 20))
    _set(ctx, S_REROLL, int(c.get('RefreshBattleReward') or 0))
    _set(ctx, S_RUNS, (_get(ctx, S_RUNS) & 0xffff0000) | min(0xffff, (_get(ctx, S_RUNS) & 0xffff) + 1))
    coin = c.get('InitialCoin') or [41, 0]
    set_cash(ctx, coin[0], int(coin[1]) if len(coin) > 1 else 0)
    key = c.get('KeyItem')
    if key:
        set_cash(ctx, key[0], int(key[1]) if len(key) > 1 else 0)
    chosen, v = [], _get(ctx, S_CHOSEN)
    for i in range(5):
        u = v >> (i * 6) & 63
        if 0 < u < 63:
            chosen.append(u)
    for u in chosen:
        it = _unpack(ctx, STORE_BASE, u)
        if it:
            add_item(ctx, it[0], it[1])
            _clear(ctx, STORE_BASE, u)
    _set(ctx, S_CHOSEN, 0)
    _restock(ctx)
    return {'nMapId': _get(ctx, S_MAP)}

@rpc('BagRogue_NodeWalk')
def walk(ctx, a):
    nid = int((a or {}).get('nNodeId') or 0)
    mid = _get(ctx, S_MAP)
    cfg = node_cfg(mid, nid)
    if not cfg:
        return {'sErr': 'ui.MainLock'}
    n = nodes(ctx)
    cur = node_cfg(mid, _get(ctx, S_NODE))
    pre = cfg.get('PreNode') or []
    if cur and (int(cfg['Line']) != int(cur['Line']) + 1 or not n.get(f"N{cur['NodeId']}", {}).get('C')):
        return {'sErr': 'bagrogue.massage_NodeLock'}
    if cur and pre and cur['NodeId'] not in pre:
        return {'sErr': 'bagrogue.massage_NodeLock'}
    if not cur and pre:
        return {'sErr': 'bagrogue.massage_NodeLock'}
    n[f'N{nid}'] = _make_node(ctx, cfg)
    _save_nodes(ctx, n)
    _set(ctx, S_NODE, nid)
    _set(ctx, S_CRAFT, 0); _set(ctx, S_REFORGE, 0)
    return {'nNodeId': nid}

def _finish_node(ctx, n, key):
    n[key]['C'] = 1
    n[key].pop('P', None)
    _save_nodes(ctx, n)

def _fight_rewards(ctx, n, key, cfg, stars):
    got = []
    coins = cfg.get('BattleCoin') or []
    if coins:
        tier = coins[max(0, min(len(coins), stars or 1) - 1)] if len(coins) > 1 else coins[0]
        for x in tier or []:
            if len(x) >= 5 and rewards.grant(ctx, x[:4], x[4]):
                got.append(list(x[:5]))
    node = n[key]
    bj, br = cfg.get('BattleJigsawReward'), cfg.get('BattleRelicReward')
    if bj:
        ids, ja = _choices(int(bj[0]), *_quality_range(bj[1] if len(bj) > 1 else 1))
        node['D'] = [node['D'][0] if node.get('D') else 0, ids]
        node['JA'] = ja
        node['P'] = 1
    elif br:
        ids = _relic_choices(ctx, int(br))
        node['D'] = [node['D'][0] if node.get('D') else 0, [], ids]
        node['P'] = 1
    if not node.get('P'):
        node['C'] = 1
    _save_nodes(ctx, n)
    return got

def _stars(v):
    v = int(v or 0)
    return bin(v & 0xff).count('1') if v > 3 else v

@rpc('BagRogue_EnterLevel')
def enter(ctx, a):
    seed = random.randint(1, 99999)
    ctx.session['bagrogue'] = seed
    return {'nSeed': seed, 'nID': (a or {}).get('nID')}

def _record(ctx, a, win):
    rec = _sget(ctx, STR_RECORD, {})
    score, t = int(a.get('nScore') or 0), int(a.get('nTime') or 0)
    rec['CurScore'], rec['CurTime'] = score, t
    if score > int(rec.get('BestScore') or 0):
        rec['BestScore'], rec['BestTime'] = score, t
    if score > int(rec.get('TotalBestScore') or 0):
        rec['TotalBestScore'], rec['TotalBestTime'] = score, t
        rec['roleformation'] = a.get('tbRoleFormation') or []
    _sset(ctx, STR_RECORD, rec)

def _unlock_ending(ctx, sid):
    s = next((r for r in _t('story') if r.get('Id') == sid), None)
    et = int((s or {}).get('EndingType') or 0)
    if 0 < et < 30:
        _set(ctx, S_ENDING, _get(ctx, S_ENDING) | 1 << et)

@rpc('BagRogue_LevelSettlement')
def settle(ctx, a):
    a = a or {}
    ctx.session.pop('bagrogue', None)
    n, node, cfg = _cur(ctx)
    key = f'N{_get(ctx, S_NODE)}'
    if not node or not cfg:
        return {'tbAward': []}
    got = []
    if node.get('T') == ENDING:
        _record(ctx, a, True)
    elif node.get('T') == BOSS:
        if not node.get('C'):
            for x in (cfg.get('BattleCoin') or [[]])[0] or []:
                if len(x) >= 5 and rewards.grant(ctx, x[:4], x[4]):
                    got.append(list(x[:5]))
            _unlock_ending(ctx, int((node.get('D') or [0])[0]))
            _finish_node(ctx, n, key)
    elif node.get('T') == FIGHT and not node.get('C') and not node.get('P'):
        got = _fight_rewards(ctx, n, key, cfg, _stars(a.get('nStar')))
    from . import quests
    quests.event(ctx, 14)
    return {'tbAward': got}

@rpc('BagRogue_LevelMoppingUp')
def mop_up(ctx, a):
    n, node, cfg = _cur(ctx)
    key = f'N{_get(ctx, S_NODE)}'
    if not node or not cfg or node.get('T') != FIGHT or node.get('C') or node.get('P'):
        return {'sErr': 'ui.MainLock'}
    cost = int(cfg.get('JumpLevelConsume') or 0)
    if not cfg.get('JumpLevelConsume') or cash(ctx, key_id(ctx)) < cost:
        return {'sErr': 'bagrogue.massage_KeyCountNotEnough'}
    set_cash(ctx, key_id(ctx), cash(ctx, key_id(ctx)) - cost)
    return {'tbAward': _fight_rewards(ctx, n, key, cfg, 1)}

@rpc('BagRogue_LevelSelectAward')
def select_award(ctx, a):
    n, node, cfg = _cur(ctx)
    key = f'N{_get(ctx, S_NODE)}'
    idx = int((a or {}).get('nSelectIdx') or 0)
    if not node or not node.get('P') or node.get('C'):
        return {'sErr': 'ui.MainLock'}
    d = node.get('D') or []
    if len(d) > 1 and d[1]:
        if not 1 <= idx <= len(d[1]):
            return {'sErr': 'tip.BadParam'}
        u = add_item(ctx, int(d[1][idx - 1]), (node.get('JA') or {}).get(f'J{idx}') or [])
        _finish_node(ctx, n, key)
        return {'nUniqueId': u}
    if len(d) > 2 and d[2]:
        if not 1 <= idx <= len(d[2]):
            return {'sErr': 'tip.BadParam'}
        add_relic(ctx, int(d[2][idx - 1]))
        _finish_node(ctx, n, key)
        return {}
    _finish_node(ctx, n, key)
    return {}

@rpc('BagRogue_AwardRefresh')
def award_refresh(ctx, a):
    n, node, cfg = _cur(ctx)
    if not node or not node.get('P') or node.get('C') or _get(ctx, S_REROLL) <= 0:
        return {'sErr': 'bagrogue.massage_FlushCountNotEnough'}
    _set(ctx, S_REROLL, _get(ctx, S_REROLL) - 1)
    d = node.get('D') or []
    if len(d) > 1 and d[1]:
        bj = cfg.get('BattleJigsawReward') or [3, [1, 1]]
        ids, ja = _choices(len(d[1]) or int(bj[0]), *_quality_range(bj[1] if len(bj) > 1 else 1))
        node['D'][1], node['JA'] = ids, ja
    elif len(d) > 2 and d[2]:
        node['D'][2] = _relic_choices(ctx, len(d[2]))
    _save_nodes(ctx, n)
    return {}

def _add_grids(ctx, k):
    top = max((int(r.get('ID') or 0) for r in _t('bagunlock')), default=72)
    now = _get(ctx, S_GRIDS)
    over = max(0, now + k - top)
    _set(ctx, S_GRIDS, min(top, now + k))
    if over:
        vt = conf(ctx).get('VolumeTransform') or [41, 30]
        set_cash(ctx, vt[0], cash(ctx, vt[0]) + int(vt[1]) * over)

def _map_reward_store(ctx):
    acc = _sget(ctx, STR_MAP_REWARD, [])
    n = nodes(ctx)
    for r in map_nodes(_get(ctx, S_MAP)):
        if n.get(f"N{r['NodeId']}", {}).get('C'):
            _merge(acc, r.get('Reward') or [])
    _sset(ctx, STR_MAP_REWARD, acc)

def _merge(acc, items_):
    for x in items_:
        if not isinstance(x, list) or len(x) < 5:
            continue
        same = next((y for y in acc if y[:4] == x[:4]), None)
        if same:
            same[4] += int(x[4])
        else:
            acc.append(list(x[:5]))

@rpc('BagRogue_SelectAdventure')
def select_adventure(ctx, a):
    n, node, cfg = _cur(ctx)
    key = f'N{_get(ctx, S_NODE)}'
    idx = int((a or {}).get('nSelectIdx') or 0)
    if not node or node.get('C') or node.get('T') != ADVENTURE:
        return {'sErr': 'bagrogue.massage_NodeExecuted'}
    d = node.get('D') or []
    if not 1 <= idx <= len(d):
        return {'sErr': 'tip.BadParam'}
    choice = d[idx - 1]
    adv = next((r for r in _t('adventure') if r.get('Id') == choice[0]), None) or {}
    t, opt = adv.get('OptionType'), adv.get('Option') or []
    if adv.get('UnlockEnding') and not any(_get(ctx, S_ENDING) >> int(e) & 1 for e in adv['UnlockEnding']):
        return {'sErr': 'ui.MainLock'}
    branch = (cfg or {}).get('StoryBranch')
    if branch and idx <= len(branch):
        br = _sget(ctx, STR_BRANCH, [])
        br.append(int(branch[idx - 1]))
        _sset(ctx, STR_BRANCH, br)
    out = {}
    if t in (1, 6) and len(choice) > 1:
        if t == 6:
            cost = int(opt[1]) if len(opt) > 1 else 0
            if cash(ctx, key_id(ctx)) < cost:
                return {'sErr': 'bagrogue.massage_KeyCountNotEnough'}
            set_cash(ctx, key_id(ctx), cash(ctx, key_id(ctx)) - cost)
        out['nUniqueId'] = add_item(ctx, int(choice[1]), (node.get('JA') or {}).get(f'J{idx}') or [])
    elif t == 2:
        set_cash(ctx, coin_id(ctx), cash(ctx, coin_id(ctx)) + int(opt[0] if opt else 0))
    elif t == 3:
        _add_grids(ctx, int(opt[0] if opt else 0))
    elif t == 5:
        set_cash(ctx, key_id(ctx), cash(ctx, key_id(ctx)) + int(opt[0] if opt else 0))
    elif t == 4 and opt:
        n[key]['C'] = 1
        _save_nodes(ctx, n)
        _map_reward_store(ctx)
        _save_nodes(ctx, {})
        _set(ctx, S_MAP, int(opt[0])); _set(ctx, S_NODE, 0)
        return {'nMapId': int(opt[0])}
    _finish_node(ctx, n, key)
    return out

def _shop_node(ctx):
    n, node, cfg = _cur(ctx)
    if not node or node.get('T') != SHOP:
        return n, None, None
    st = next((r for r in _t('store') if r.get('Id') == (cfg or {}).get('StoreId')), None)
    return n, node, st

@rpc('BagRogue_StoreBuyItem')
def store_buy(ctx, a):
    n, node, st = _shop_node(ctx)
    idx = int((a or {}).get('nSelectIdx') or 0)
    if not node or not 1 <= idx <= len(node.get('D') or []) or int(node.get('S') or 0) >> idx & 1:
        return {'sErr': 'tip.BadParam'}
    tp = int(node['D'][idx - 1])
    price = int((jigsaw(tp) or {}).get('Price') or 0)
    if cash(ctx, coin_id(ctx)) < price:
        return {'sErr': 'bagrogue.massage_StoreCoinNotEnough'}
    set_cash(ctx, coin_id(ctx), cash(ctx, coin_id(ctx)) - price)
    node['S'] = int(node.get('S') or 0) | 1 << idx
    node['C'] = 1
    _save_nodes(ctx, n)
    return {'nUniqueId': add_item(ctx, tp, (node.get('JA') or {}).get(f'J{idx}') or [])}

@rpc('BagRogue_RefreshStore')
def store_refresh(ctx, a):
    n, node, st = _shop_node(ctx)
    if not node:
        return {'sErr': 'tip.BadParam'}
    costs = (st or {}).get('RefreshCost') or [0]
    r = int(node.get('R') or 0)
    cost = int(costs[min(r, len(costs) - 1)])
    if cash(ctx, coin_id(ctx)) < cost:
        return {'sErr': 'bagrogue.massage_StoreCoinNotEnough'}
    set_cash(ctx, coin_id(ctx), cash(ctx, coin_id(ctx)) - cost)
    cfg = node_cfg(_get(ctx, S_MAP), _get(ctx, S_NODE))
    fresh = _shop(ctx, cfg or {})
    node.update({'D': fresh['D'], 'JA': fresh['JA'], 'S': 0, 'R': r + 1, 'C': 1})
    _save_nodes(ctx, n)
    return {}

@rpc('BagRogue_SellItem')
def sell(ctx, a):
    u = int((a or {}).get('nUniqueId') or 0)
    it = _unpack(ctx, BAG, u) if 1 <= u <= MAX_ITEMS else None
    if not it:
        return {'sErr': 'tip.BadParam'}
    remove_item(ctx, u)
    set_cash(ctx, coin_id(ctx), cash(ctx, coin_id(ctx)) + int((jigsaw(it[0]) or {}).get('DiscardPrice') or 0))
    return {'nUniqueId': u}

@rpc('BagRogue_EquipBag')
def equip(ctx, a):
    lay = _sget(ctx, STR_LAYOUT, {})
    for e in (a or {}).get('tbList') or []:
        if not isinstance(e, list) or not e:
            continue
        u = int(e[0] or 0)
        if not 1 <= u <= MAX_ITEMS or not _unpack(ctx, BAG, u):
            continue
        if len(e) > 1 and e[1]:
            lay.pop(f'A{u}', None)
        elif len(e) > 3:
            lay[f'A{u}'] = [int(e[2]), int(e[3])]
    _sset(ctx, STR_LAYOUT, lay)
    _restock(ctx)
    return {}

def _next_quality(tp):
    j = jigsaw(tp) or {}
    return next((int(r['ID']) for r in _t('jigsaw') if r.get('SubID') == j.get('SubID')
                 and int(r.get('Quality') or 0) == int(j.get('Quality') or 0) + 1), 0)

@rpc('BagRogue_UpgradeItem')
def upgrade(ctx, a):
    a = a or {}
    ua, ub = int(a.get('nUniqueA') or 0), int(a.get('nUniqueB') or 0)
    ia = _unpack(ctx, BAG, ua) if 1 <= ua <= MAX_ITEMS else None
    ib = _unpack(ctx, BAG, ub) if 1 <= ub <= MAX_ITEMS else None
    if not ia or not ib or ua == ub or ia[0] != ib[0]:
        return {'sErr': 'ui.TxtScanFail'}
    up = _next_quality(ia[0])
    if not up:
        return {'sErr': 'ui.TxtScanFail'}
    need = len((jigsaw(up) or {}).get('AffixRule') or [])
    aff = list(ia[1])
    if len(aff) < min(4, need):
        aff += [x for x in roll_affixes(up) if x not in aff][:min(4, need) - len(aff)]
    remove_item(ctx, ub)
    _pack(ctx, BAG, ua, up, aff)
    _riki(ctx, RIKI, int((jigsaw(up) or {}).get('RikiId') or 0))
    return {'nUniqueA': ua, 'nUniqueB': ub}

@rpc('BagRogue_DoCraftItem')
def craft(ctx, a):
    a = a or {}
    n, node, st = _shop_node(ctx)
    ua, ub = int(a.get('nUniqueIdA') or 0), int(a.get('nUniqueIdB') or 0)
    ia = _unpack(ctx, BAG, ua) if 1 <= ua <= MAX_ITEMS else None
    ib = _unpack(ctx, BAG, ub) if 1 <= ub <= MAX_ITEMS else None
    if not node or not st or not st.get('OpenCrafting') or not ia or not ib or ua == ub or node.get('CD'):
        return {'sErr': 'ui.MainLock'}
    cost = int(st.get('CraftingCost') or 0)
    if _get(ctx, S_CRAFT) >= int(st.get('CraftingCount') or 0) or cash(ctx, coin_id(ctx)) < cost:
        return {'sErr': 'bagrogue.massage_StoreCoinNotEnough'}
    qa, qb = int((jigsaw(ia[0]) or {}).get('Quality') or 1), int((jigsaw(ib[0]) or {}).get('Quality') or 1)
    q = min(5, qa + 1) if qa == qb else max(qa, qb)
    set_cash(ctx, coin_id(ctx), cash(ctx, coin_id(ctx)) - cost)
    _set(ctx, S_CRAFT, _get(ctx, S_CRAFT) + 1)
    remove_item(ctx, ua); remove_item(ctx, ub)
    ids, ja = _choices(3, q, q)
    node['CD'], node['CJA'] = ids, ja
    _save_nodes(ctx, n)
    return {}

@rpc('BagRogue_SelectCraftItem')
def select_craft(ctx, a):
    n, node, st = _shop_node(ctx)
    idx = int((a or {}).get('nIndex') or 0)
    if not node or not node.get('CD') or not 1 <= idx <= len(node['CD']):
        return {'sErr': 'tip.BadParam'}
    u = add_item(ctx, int(node['CD'][idx - 1]), (node.get('CJA') or {}).get(f'J{idx}') or [])
    node.pop('CD', None); node.pop('CJA', None)
    _save_nodes(ctx, n)
    return {'nUniqueId': u}

@rpc('BagRogue_ReforgeItem')
def reforge(ctx, a):
    a = a or {}
    n, node, st = _shop_node(ctx)
    u = int(a.get('nUniqueId') or 0)
    it = _unpack(ctx, BAG, u) if 1 <= u <= MAX_ITEMS else None
    if not node or not st or not st.get('OpenReforge') or not it:
        return {'sErr': 'ui.MainLock'}
    j = jigsaw(it[0]) or {}
    costs = st.get('ReforgeCost') or [0]
    cost = int(costs[min(len(costs), int(j.get('Quality') or 1)) - 1])
    if _get(ctx, S_REFORGE) >= int(st.get('ReforgeCount') or 0) or cash(ctx, coin_id(ctx)) < cost:
        return {'sErr': 'bagrogue.massage_StoreCoinNotEnough'}
    aff, rules = list(it[1]), j.get('AffixRule') or []
    for i in a.get('tbAffixIdx') or []:
        i = int(i)
        if not 1 <= i <= len(aff) or i > len(rules):
            continue
        rule = rules[i - 1]
        lo, hi = (list(rule[1]) + [1, 1])[:2] if isinstance(rule[1], list) else (1, 1)
        cand = [r for r in _t('affixgroup') if r.get('GroupID') == rule[0] and lo <= int(r.get('Level') or 1) <= hi
                and r.get('AffixID') not in aff]
        pick = _weighted(cand)
        if pick:
            aff[i - 1] = int(pick['AffixID'])
    set_cash(ctx, coin_id(ctx), cash(ctx, coin_id(ctx)) - cost)
    _set(ctx, S_REFORGE, _get(ctx, S_REFORGE) + 1)
    _pack(ctx, BAG, u, it[0], aff)
    return {}

@rpc('BagRogue_SaveItemToExternStorage')
def save_to_storage(ctx, a):
    a = a or {}
    u = int(a.get('nUniqueId') or 0)
    it = _unpack(ctx, BAG, u) if 1 <= u <= MAX_ITEMS else None
    n, node, cfg = _cur(ctx)
    if not it or not node or node.get('T') != ENDING or node.get('S'):
        return {'sErr': 'tip.BadParam'}
    used = {x for x, _, _ in stored(ctx)}
    limit = min(MAX_STORE, int(conf(ctx).get('SaveVolume') or MAX_STORE))
    s = next((i for i in range(1, limit + 1) if i not in used), 0)
    if not s:
        return {'sErr': 'bagrogue.massage_SaveVolumeFull'}
    _pack(ctx, STORE_BASE, s, it[0], it[1])
    _set(ctx, S_SAVED, it[0])
    node['S'] = 1
    _save_nodes(ctx, n)
    return {'tbExternItem': [s, it[0], it[1]]}

@rpc('BagRogue_RemoveExternStorageItem')
def remove_from_storage(ctx, a):
    u = int((a or {}).get('nUniqueId') or 0)
    if 1 <= u <= MAX_STORE and _unpack(ctx, STORE_BASE, u):
        _clear(ctx, STORE_BASE, u)
        v, keep = _get(ctx, S_CHOSEN), 0
        for i, x in enumerate(x for x in (v >> (k * 6) & 63 for k in range(5)) if x and x != u):
            keep |= x << (i * 6)
        _set(ctx, S_CHOSEN, keep)
    return {'nUniqueId': u}

@rpc('BagRogue_SelectExternStorageItem')
def select_storage(ctx, a):
    if _get(ctx, S_MAP):
        return {}
    limit = int(conf(ctx).get('MaxInitialJigsawCount') or 3)
    v = 0
    ids = [int(x) for x in ((a or {}).get('tbUniqueId') or []) if 1 <= int(x) <= MAX_STORE and _unpack(ctx, STORE_BASE, int(x))]
    for i, u in enumerate(ids[:min(5, limit)]):
        v |= u << (i * 6)
    _set(ctx, S_CHOSEN, v)
    return {}

def run_rewards(ctx):
    acc = _sget(ctx, STR_MAP_REWARD, [])
    n = nodes(ctx)
    for r in map_nodes(_get(ctx, S_MAP)):
        if n.get(f"N{r['NodeId']}", {}).get('C'):
            _merge(acc, r.get('Reward') or [])
    return acc

@rpc('BagRogue_NodeFinish')
def node_finish(ctx, a):
    if not _get(ctx, S_MAP):
        return {'tbAward': []}
    n = nodes(ctx)
    win = any(v.get('T') in (ENDING, BOSS) and (v.get('C') or v.get('T') == ENDING) for v in n.values())
    for v in n.values():
        if v.get('T') == ENDING and v.get('D'):
            _unlock_ending(ctx, int(v['D'][0]))
    got = []
    for x in run_rewards(ctx):
        if rewards.grant(ctx, x[:4], x[4]):
            got.append(list(x[:5]))
    if win:
        _set(ctx, S_RUNS, (_get(ctx, S_RUNS) & 0xffff) | min(0xffff, (_get(ctx, S_RUNS) >> 16) + 1) << 16)
    _reset_run(ctx)
    set_cash(ctx, coin_id(ctx), 0)
    return {'tbAward': got}

@rpc('BagRogue_GetQuestAward')
def quest_award(ctx, a):
    from . import quests
    d, w, nm = quest_lists()
    q, got = {r['ID']: r for r in gamedata.table('achievement/activity_quest') if 'ID' in r}, []
    for i in (a or {}).get('tbIdList') or []:
        i = int(i)
        if i in q and i in d | w | nm:
            got += quests._claim(ctx, quests.G_QUEST, i, q[i]) or []
    return {'tbAwardList': got}

@rpc('BagRogue_ExFightLog')
def ex_log(ctx, a):
    ctx.reply_api = False
    return None
