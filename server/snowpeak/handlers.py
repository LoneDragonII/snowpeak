"""Server-side handlers for the client's me:CallGS("Name", json) calls.

A handler gets (ctx, args) and returns the JSON value for the NtfScript reply (None -> empty), after
making changes on ctx.account and recording them in ctx.sync. By default the reply goes out under the
same name as the call; set ctx.reply_api when the client listens under another name (e.g. Lineup_Update
is answered as "UpdateLineup"), or ctx.reply_api = False for no script reply at all.
Call names and argument shapes come from the 3.6 client Lua scripts (research/gamedata/rpc_api_list.md).
Semantics cross-checked against MikuSB (MIT, https://github.com/MikuLeaks/MikuSB) where noted.
"""
HANDLERS = {}
ERROR_REPLY = {}

def rpc(name):
    def deco(fn):
        HANDLERS[name] = fn
        return fn
    return deco

# card slots (same as the login blob / MikuSB ItemCardSlotTypeEnum)
SLOT_WEAPON, SLOT_SKIN, SLOT_WEAPON_SKIN = 4, 5, 6
FLAG_USE = 1   # item flag bit: equipped / in use (official saves: set on every equipped weapon and logistics module)

def _use(ctx, it, on):
    if not it:
        return
    f = int(it.get('Flag', 0))
    nf = f | FLAG_USE if on else f & ~FLAG_USE
    if nf != f:
        it['Flag'] = nf
        ctx.sync.item(it)

@rpc('GirlSkin_Change')
def girl_skin_change(ctx, a):
    acc = ctx.account
    card, skin = acc.item(a['CardId']), acc.item(a['Id'])
    if not card or not skin:
        return None
    old = acc.item(acc.slot(card, SLOT_SKIN))
    if old is not skin:
        _use(ctx, old, False)
    acc.set_slot(card, SLOT_SKIN, skin['Id'])
    _use(ctx, skin, True)
    ctx.sync.item(card)
    ctx.dirty = True
    return None

def _card_holding(acc, weapon_id, exclude=None):
    for c in acc.p['Items']:
        if c is not exclude and (c['Template'] & 0xffff) == 1 and acc.slot(c, SLOT_WEAPON) == weapon_id:
            return c
    return None

@rpc('Weapon_Replace')
def weapon_replace(ctx, a):
    """Equip a free weapon. (A weapon held by another character is swapped with Weapon_Exchange by the client.)"""
    acc = ctx.account
    card, weapon = acc.item(a['CardId']), acc.item(a['Id'])
    if not card or not weapon:
        return None
    holder = _card_holding(acc, weapon['Id'], exclude=card)
    if holder:
        return weapon_exchange(ctx, {'CardIdA': card['Id'], 'CardIdB': holder['Id']})
    old = acc.item(acc.slot(card, SLOT_WEAPON))
    if old is not weapon:
        _use(ctx, old, False)
    acc.set_slot(card, SLOT_WEAPON, weapon['Id'])
    _use(ctx, weapon, True)
    ctx.sync.item(card)
    ctx.dirty = True
    return None

@rpc('Weapon_Exchange')
def weapon_exchange(ctx, a):
    """Two characters swap weapons (both stay in use)."""
    acc = ctx.account
    ca, cb = acc.item(a.get('CardIdA')), acc.item(a.get('CardIdB'))
    if not ca or not cb:
        return None
    wa, wb = acc.slot(ca, SLOT_WEAPON), acc.slot(cb, SLOT_WEAPON)
    acc.set_slot(ca, SLOT_WEAPON, wb); acc.set_slot(cb, SLOT_WEAPON, wa)
    ctx.sync.item(ca); ctx.sync.item(cb)
    ctx.dirty = True
    return None

def _lineup(ctx, d):
    lu = ctx.account.set_lineup(int(d.get('index', 0)), d.get('name', ''), int(d.get('member1', 0)),
                                int(d.get('member2', 0)), int(d.get('member3', 0)))
    ctx.lineups.append(lu)

@rpc('Lineup_Update')
def lineup_update(ctx, a):
    # the client only registers s2c "UpdateLineup" (Formation.lua); replying as "Lineup_Update" raises a Lua error
    _lineup(ctx, a); ctx.dirty = True
    ctx.reply_api = 'UpdateLineup'
    return {}

@rpc('Lineups_Update')
def lineups_update(ctx, a):
    for d in a or []:
        _lineup(ctx, d)
    ctx.dirty = True
    ctx.reply_api = 'UpdateLineup'
    return {}

# calls whose only purpose is telemetry / client logging: acknowledge, no state
for _n in ('ExtendFightLog', 'ExtendFightDynamicLog', 'Online_ClientLog', 'LanguageChange',
           'Achievement_OnAddSomeOne', 'Launch_OnCloseLoadingLog',
           'Repression_Chapter_FirstEnter', 'Online_FirstPop'):
    HANDLERS[_n] = lambda ctx, a: setattr(ctx, 'reply_api', False)   # the client has no s2c handler for these

# ---------------- stages ----------------
import random as _random
from . import config, gamedata, rewards, starter

def _new_seed():
    return _random.randint(1, 99999)

@rpc('Daily_EnterLevel')
def daily_enter(ctx, a):
    lv = gamedata.by_id('daily/level').get(int(a.get('nLevelID', 0)))
    if not lv:
        return {'sErr': 'tip.not_open'}
    mult = max(1, int(a.get('nMultiple') or 1))
    cost = (lv.get('ConsumeVigor') or [0, 0])[-1] * mult
    if rewards.vigor(ctx) < cost:
        return {'sErr': 'error.vigor_not_enough'}
    seed = _new_seed()
    ctx.session['level'] = {'kind': 'daily', 'id': lv['ID'], 'seed': seed, 'mult': mult, 'team': a.get('nTeamID')}
    return {'nSeed': seed}

def _daily_rewards(ctx, lv, mult, team=None):
    rng = _random.Random()
    runs = []
    for _ in range(mult):
        runs.append(rewards.roll_and_grant(ctx, lv.get('BaseDropID'), 2, rng)
                    + rewards.roll_and_grant(ctx, lv.get('RandomDropID'), 3, rng))
    rewards.spend_vigor(ctx, (lv.get('ConsumeVigor') or [0, 0])[-1] * mult)
    from . import house_life
    house_life.fight_love(ctx, team, (lv.get('ConsumeVigor') or [0, 0])[-1] * mult)
    from . import supportpity
    supportpity.on_runs(ctx, lv['ID'], mult)
    if lv.get('PlayerExp'):
        rewards.add_player_exp(ctx, int(lv['PlayerExp']) * mult)
    for run in runs:                                   # Money per run (config.py money_per_clear)
        for m in (rewards.give_money(ctx, config.get('money_per_clear'), 2),
                  rewards.give_gold(ctx, config.get('gold_per_clear'), 2)):
            if m:
                run.append(m)
    from . import battlepass, quests
    battlepass.add_exp(ctx, config.get('bp_exp_per_clear') * mult)
    quests.event(ctx, 14, mult); quests.event(ctx, 60, mult)   # "complete any stage" / "complete Operations"
    ctx.dirty = True
    return runs

@rpc('Chapter_DealLevelSettlement')
def level_settlement(ctx, a):
    """All stage types send their settlement through here: {"sCmd": "<Type>_LevelSettlement", "tbParam": {...}}.
    The reply carries the same sCmd and the awards; the client routes it to the matching s2c handler."""
    cmd, prm = a.get('sCmd', ''), a.get('tbParam') or {}
    pending = ctx.session.pop('level', None)
    if cmd == 'Daily_LevelSettlement':
        lv = gamedata.by_id('daily/level').get(int(prm.get('nID', 0)))
        if not lv or not pending or pending.get('id') != lv['ID']:
            return {'sCmd': cmd, 'tbParam': []}
        return {'sCmd': cmd, 'tbParam': _daily_rewards(ctx, lv, pending.get('mult', 1), pending.get('team'))}
    sub = HANDLERS.get(cmd)
    if sub:
        ctx.session['level'] = pending
        return {'sCmd': cmd, 'tbParam': sub(ctx, prm)}
    return {'sCmd': cmd, 'tbParam': []}

@rpc('Daily_LevelMoppingUp')
def daily_sweep(ctx, a):
    lv = gamedata.by_id('daily/level').get(int(a.get('nLevelID', 0)))
    mult = max(1, int(a.get('nMultiple') or 1))
    if not lv or rewards.vigor(ctx) < (lv.get('ConsumeVigor') or [0, 0])[-1] * mult:
        return {'nTeamID': a.get('nTeamID'), 'tbAward': []}
    # one award list per sweep run, like the official reply
    return {'nTeamID': a.get('nTeamID'), 'tbAward': _daily_rewards(ctx, lv, mult, a.get('nTeamID'))}

@rpc('Daily_LevelFail')
def daily_fail(ctx, a):
    ctx.session.pop('level', None)
    return None

# ---------------- main story (chapter) stages ----------------
# Progress lives in attributes (client Launch.lua / ChapterLevel.lua):
#   group 21 (Launch.GID) [levelID]: bits 0-7 = stars achieved, bit 8 = first clear
#   group 22 (Launch.GPASSID) [levelID]: number of clears
GID_LEVEL, GID_PASS = 21, 22

def _chapter_level(lid):
    return gamedata.by_id('chapter/level').get(int(lid or 0))

@rpc('Chapter_EnterLevel')
def chapter_enter(ctx, a):
    lv = _chapter_level(a.get('nID'))
    if not lv:
        return {'sErr': 'tip.not_open'}
    mult = max(1, int(a.get('nMultiple') or 1))
    cost = sum((lv.get('ConsumeVigor') or [0, 0])[:2]) * mult
    if not a.get('bFree') and rewards.vigor(ctx) < cost:
        return {'sErr': 'error.vigor_not_enough'}
    seed = _new_seed()
    ctx.session['level'] = {'kind': 'chapter', 'id': lv['ID'], 'seed': seed, 'mult': mult,
                            'free': bool(a.get('bFree')), 'team': a.get('nTeamID')}
    return {'nSeed': seed}

def chapter_settle(ctx, prm, pending, level=None):
    """Returns [first-clear awards, base awards, random awards] (MikuSB's chapter reply layout, MIT).
    `level` looks a level row up by id (default: main story chapter/level; event stages pass their own table)."""
    acc = ctx.account
    lv = (level or _chapter_level)(prm.get('nID'))
    if not lv or not pending or pending.get('id') != lv['ID']:
        return [[], [], []]
    lid, mult = lv['ID'], pending.get('mult', 1)
    rng = _random.Random()
    first = acc.get_attr(GID_PASS, lid) == 0
    out = [rewards.roll_and_grant(ctx, lv.get('FirstDropID'), 1, rng) if first else [], [], []]
    if first:
        for m in (rewards.give_money(ctx, config.get('money_first_clear'), 1),
                  rewards.give_gold(ctx, config.get('gold_first_clear'), 1)):
            if m: out[0].append(m)
    for m in (rewards.give_money(ctx, config.get('money_per_clear') * mult, 2),
              rewards.give_gold(ctx, config.get('gold_per_clear') * mult, 2)):
        if m: out[1].append(m)
    for _ in range(mult):
        out[1] += rewards.roll_and_grant(ctx, lv.get('BaseDropID'), 2, rng)
        out[2] += rewards.roll_and_grant(ctx, lv.get('RandomDropID'), 3, rng)
    if not pending.get('free'):
        rewards.spend_vigor(ctx, sum((lv.get('ConsumeVigor') or [0, 0])[:2]) * mult)
        from . import house_life
        house_life.fight_love(ctx, pending.get('team'), sum((lv.get('ConsumeVigor') or [0, 0])[:2]) * mult)
    passes = acc.get_attr(GID_PASS, lid) + 1
    acc.set_attr(GID_PASS, lid, passes); ctx.sync.attr(GID_PASS, lid, passes)
    stars = int(prm.get('nStar') or 0) & 0xff          # bitmask of star tasks achieved this run
    flags = acc.get_attr(GID_LEVEL, lid) | stars | (1 << 8)
    acc.set_attr(GID_LEVEL, lid, flags); ctx.sync.attr(GID_LEVEL, lid, flags)
    if lv.get('PlayerExp'):
        rewards.add_player_exp(ctx, int(lv['PlayerExp']) * mult)
    ctx.dirty = True
    from . import battlepass, quests
    battlepass.add_exp(ctx, config.get('bp_exp_per_clear') * mult + (config.get('bp_exp_first_clear') if first else 0))
    quests.event(ctx, 14, mult)                                 # "complete any stage"
    quests.event(ctx, 2, 1, ('lvl', lid))                       # "clear stage X"
    return out

_settle_daily = level_settlement   # keep the generic dispatcher defined above

@rpc('Chapter_DealLevelSettlement')
def level_settlement_v2(ctx, a):
    cmd, prm = a.get('sCmd', ''), a.get('tbParam') or {}
    if cmd == 'Chapter_LevelSettlement':
        return {'sCmd': cmd, 'tbParam': chapter_settle(ctx, prm, ctx.session.pop('level', None))}
    return _settle_daily(ctx, a)

@rpc('Chapter_LevelFail')
def chapter_fail(ctx, a):
    ctx.session.pop('level', None)
    return None

# ---------------- new-player prologue (client Launch/Chapter/Chapter.lua Req_NewPrologue*) ----------------
# Story and fight levels 10121+/50171+ played straight after the name screen. Each settlement marks the level
# cleared (groups 21/22, like chapter stages) and grants its first-clear drop. The reply goes back under the same
# name; with bWaitServer (the last level, through Chapter_DealLevelSettlement) the client waits for it, then shows
# tbShowAward and moves on to the guide map.
@rpc('Chapter_NewPrologueEnterLevel')
def prologue_enter(ctx, a):
    seed = _new_seed()
    ctx.session['prologue'] = {'id': int(a.get('nID') or 0), 'seed': seed}
    return {'nSeed': seed}

@rpc('Chapter_NewPrologueSettlement')
def prologue_settle(ctx, a):
    acc, lid = ctx.account, int(a.get('nID') or 0)
    lv = _chapter_level(lid)
    award = []
    if lv:
        if acc.get_attr(GID_PASS, lid) == 0:
            award = rewards.roll_and_grant(ctx, lv.get('FirstDropID'), 1, _random.Random())
        passes = acc.get_attr(GID_PASS, lid) + 1
        acc.set_attr(GID_PASS, lid, passes); ctx.sync.attr(GID_PASS, lid, passes)
        flags = acc.get_attr(GID_LEVEL, lid) | 0x7 | (1 << 8)
        acc.set_attr(GID_LEVEL, lid, flags); ctx.sync.attr(GID_LEVEL, lid, flags)
        ctx.dirty = True
    if lid == starter.PROLOGUE_LAST:
        starter.give(ctx)                                # the prologue is over: the first characters
    return {'bWaitServer': a.get('bWaitServer'), 'tbShowAward': award}

@rpc('GuideLogic_SetBeginner')
def set_beginner(ctx, a):
    """"I'm new here" (1) / "I know the genre" (2) after the prologue (client Guide.lua): attr 187/1; the client
    shows veteran-only guides when it is 2. The reply closes the choice screen."""
    t = 2 if int(a.get('nType') or 1) > 1 else 1
    ctx.account.set_attr(187, 1, t); ctx.sync.attr(187, 1, t)
    ctx.dirty = True
    return {}

@rpc('ReservationReward_Gain')
def reservation_reward(ctx, a):
    """Pre-registration reward check when the lobby opens (umg_main.lua, while attr 110/1 is 0): no reward offline,
    just mark it done so it is not asked again. The client has no reply handler."""
    ctx.account.set_attr(110, 1, 1); ctx.sync.attr(110, 1, 1)
    ctx.dirty = True
    ctx.reply_api = False

@rpc('Chapter_SyncGuideLevelPassData')
def sync_guide_levels(ctx, a):
    """The client keeps its own count of cleared prologue levels (Chapter.lua SyncGuideLevelPassData, sent at login):
    {"tbData": [[levelID, clears], ...]}. Levels the server has not recorded (e.g. played before their settlement
    was answered) are marked cleared, so the prologue chapter shows the right progress. No client reply handler."""
    ctx.reply_api = False
    for row in (a or {}).get('tbData') or []:
        try:
            lid, n = int(row[0]), int(row[1])
        except (TypeError, ValueError, IndexError):
            continue
        if n <= 0 or not _chapter_level(lid) or ctx.account.get_attr(GID_PASS, lid) >= n:
            continue
        ctx.account.set_attr(GID_PASS, lid, n); ctx.sync.attr(GID_PASS, lid, n)
        flags = ctx.account.get_attr(GID_LEVEL, lid) | 0x7 | (1 << 8)
        ctx.account.set_attr(GID_LEVEL, lid, flags); ctx.sync.attr(GID_LEVEL, lid, flags)
        ctx.dirty = True

# client logging only
for _n in ('FavMailLog', 'SettingChange', 'GuideLogic_WriteGuideLog', 'OnlineActivity_Request'):
    HANDLERS[_n] = lambda ctx, a: setattr(ctx, 'reply_api', False)

@rpc('Chapter_GetStarAward')
def chapter_star_award(ctx, a):
    """Chapter star rewards. chapter_main row (ID + Difficult): Level = level ids, StarAward = [[stars, [[g,d,p,l,n]...]], ...].
    Claimed tiers: bitmask in attribute group 20 (Chapter.GID_MASK), sid = chapterID << 8 | difficulty (Chapter.lua).
    nIndex = -1 claims every reachable tier."""
    acc = ctx.account
    cid, diff = int(a.get('nChapterID') or 0), int(a.get('nDifficult') or 1)
    ch = next((r for r in gamedata.table('chapter/chapter_main') if r.get('ID') == cid and int(r.get('Difficult') or 1) == diff), None)
    if not ch:
        return {'tbAward': []}
    tiers = ch.get('StarAward') or []
    stars = sum(bin(acc.get_attr(GID_LEVEL, lid) & 0xff).count('1') for lid in ch.get('Level') or [])
    sid = cid << 8 | diff
    claimed = acc.get_attr(20, sid)
    nidx = int(a.get('nIndex', -1))
    got = []
    for i in (range(len(tiers)) if nidx < 0 else [nidx]):
        if i >= len(tiers) or claimed >> i & 1 or not isinstance(tiers[i], list) or stars < (tiers[i][0] or 0):
            continue
        for r in (tiers[i][1] if len(tiers[i]) > 1 else []):
            if rewards.grant(ctx, r[:4], r[4]):
                got.append(r)
        claimed |= 1 << i
    acc.set_attr(20, sid, claimed); ctx.sync.attr(20, sid, claimed)
    ctx.dirty = True
    return {'tbAward': got}
# feature modules register their own handlers
from . import shops  # noqa: E402,F401
from . import mall  # noqa: E402,F401
from . import items  # noqa: E402,F401
from . import lobby  # noqa: E402,F401
from . import events  # noqa: E402,F401
from . import dlc_chapter  # noqa: E402,F401
from . import gacha  # noqa: E402,F401
from . import activities  # noqa: E402,F401
from . import battlepass  # noqa: E402,F401
from . import quests  # noqa: E402,F401
from . import features  # noqa: E402,F401
from . import defend  # noqa: E402,F401
from . import bosschallenge  # noqa: E402,F401
from . import seasonboss  # noqa: E402,F401
from . import puzzle  # noqa: E402,F401
from . import donoduel  # noqa: E402,F401
from . import house  # noqa: E402,F401
from . import trials  # noqa: E402,F401
from . import climbtower  # noqa: E402,F401
from . import girlrush  # noqa: E402,F401
from . import sevenday  # noqa: E402,F401
from . import nita  # noqa: E402,F401
from . import aliendefense  # noqa: E402,F401
from . import starwish  # noqa: E402,F401
from . import farmwar  # noqa: E402,F401
from . import dreamcard  # noqa: E402,F401
from . import fishing  # noqa: E402,F401
from . import vircapture  # noqa: E402,F401
from . import vircapture_build  # noqa: E402,F401
from . import chess  # noqa: E402,F401
from . import levelmodes  # noqa: E402,F401
from . import climbtowerlogic  # noqa: E402,F401
from . import growth  # noqa: E402,F401
from . import growth_weapon  # noqa: E402,F401
from . import growth_support  # noqa: E402,F401
from . import itemops  # noqa: E402,F401
from . import extras  # noqa: E402,F401
from . import worldboss  # noqa: E402,F401
from . import rmol  # noqa: E402,F401
from . import decrypt  # noqa: E402,F401
from . import rogue3d  # noqa: E402,F401
from . import bagrogue  # noqa: E402,F401
from . import bosspvp  # noqa: E402,F401
from . import darkzone  # noqa: E402,F401
from . import riki  # noqa: E402,F401
from . import profile  # noqa: E402,F401
from . import supportpity  # noqa: E402,F401
from . import extramission  # noqa: E402,F401
from . import rogue3d_score  # noqa: E402,F401
from . import rogue3d_journey  # noqa: E402,F401
from . import rogue3d_lottery  # noqa: E402,F401
from . import vircapture_missions  # noqa: E402,F401
from . import rogue3d_uav  # noqa: E402,F401
from . import dlcrogue  # noqa: E402,F401
from . import element  # noqa: E402,F401
from . import explore  # noqa: E402,F401
from . import playerreturn  # noqa: E402,F401
from . import limitedrole  # noqa: E402,F401
from . import onlineboss  # noqa: E402,F401
