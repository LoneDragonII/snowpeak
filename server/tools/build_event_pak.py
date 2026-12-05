"""Build the Snowpeak event pak: the chosen past event, all of it open at once, on the real clock.

The client opens event content by comparing dates in its tables with "now" (the login Timestamp). Before, the server
ran its clock at one moment inside the event, so content that unlocked in steps was partly closed and no new day ever
came (no daily resets). This pak re-dates the chosen event instead, and the server keeps real time:
  - every table row of the event's period (its features, story parts, shop, missions, minigames, sub-activities, the
    banners and the battle pass season of that time) gets its start dates moved to EARLY (the day before the event was
    chosen, data/event.json "since") and its end dates to LATE (2099-12-31 23:59);
  - rows of other periods are left alone, so with the real clock they stay closed (only this event is live);
  - tables whose rows name their event (BY_DLC_ID: the Defense acts' DlcId) take that event's rows whatever their dates
    (events 2 and 3 carry their 2022 mainland dates there, a year before the global event window), and the rows the
    event's own dlc_activities row names (LINKED: its TryID trials, ShopID shops, MissionID mission groups) always go in,
    and so do the feature rows its hub buttons point at (FUNC_LINKED: DlcFuncConfId, and the FunConfigID tables and
    fixed config ids (HUB_CALLS) of the older hub scripts; e.g. event 33's puzzle activity 390 carries the dates of its
    later rerun, event 2's hunting ground its mainland dates).
The last event's period runs to the end of the service (SHUTDOWN_END), so the smaller activities, shops and seasons of
the months after it (summer to December 2026) come with it; banners (OWN_WINDOW_ONLY) keep the event's own period.
Birthday letters (riki/wishmail) get rows for the years after the service (later_years).
Permanent modes past the official service: a row that ran over 400 days and was scheduled to end between November
2026 and the end of 2027 (the shutdown; e.g. the roguelike's season list) gets its end moved to LATE, with or without an
event. Rotating schedules are never re-dated by an event: the weekly Boss Challenge and the challenge tower pick their
own periods on the server (snowpeak/bosspvp.py, snowpeak/climbtowerlogic.py).
Open-world area unlock tables (UNLOCK_AT: level_region_control, EndTime = when the area opens) are never re-dated
either: their past dates mean every area is open; re-dated, the areas would open in 2099.
Which date is a start and which an end comes from the column (EndTime, CloseEndTime... = end); a cell with several dates
({start, end}) keeps that order; conditions (Condition*, CheckEx: account-creation checks) are never touched.
Tables already changed by other Snowpeak paks (mall, gacha...) are read from those paks, so their changes stay.
The same tables go to data/overrides_event/ as JSON for the server (snowpeak/gamedata.py reads them first).

usage: python tools/build_event_pak.py --settings <extracted Settings dir> --game <run copy> [--event N|off] [--dry-run]
  --event defaults to data/event.json. No event = only the permanent-mode extensions.
  writes <game>/Game/Content/Paks/mods/Patch_Snowpeak_Event-Universal_93_P.pak
"""
import argparse, glob, json, os, re, shutil, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'research', 'tools'))
from pakwriter import write_pak
import convert_tables
from snowpeak import clock

PAK_NAME = 'Patch_Snowpeak_Event-Universal_93_P.pak'
MOUNT = '../../../Game/Content/Settings/'
DATA = os.environ.get('SNOWPEAK_DATA', os.path.join(HERE, '..', 'data'))
OUT_JSON = os.path.join(DATA, 'overrides_event')
LATE = '209912312359'
BY_DLC_ID = {'challenge/defend/defend_act.txt': 'DlcId'}
LINKED = {'TryID': 'activity/activities.txt', 'ShopID': 'dlc/dlc_shop.txt', 'MissionID': 'dlc/dlc_mission_time.txt'}
FUNC_LINKED = {
    'Refresh': ('dlc/dlc1/chapter/chapter.txt', None), 'Vircapture': ('dlc/vircapture/timelist.txt', None),
    'Puzzle': ('activity/activities.txt', None), 'Former': ('activity/activities.txt', None),
    'Nita': ('activity/activities.txt', None), 'Rogue': ('dlc/rogue3d/server_10_season.txt', None),
    'Bagrogue': ('dlc/bag_rogue/timelist.txt', None), 'Celebrate': ('dlc/starwish/main.txt', None),
    'Richmen': ('challenge/chess/chess.txt', None), 'Rmol': ('_Mod/RMOL/config/main.txt', None),
    'Dorm': ('house/MessageActivity/ActivityTime.txt', None), 'Farmwar': ('farmwar/farmwarout.txt', None),
    'Donoduel': ('dlc/DonoDuel/donoduel_season.txt', None), 'Mow': ('dlc/AlienDefense/alienlist.txt', None),
    'ClimbTower': ('dlc/climb_tower/climbtower_season.txt', None), 'Sevendays': ('fun_timed/fun_timed.txt', None),
    'Girlrush': ('girlrush/girlrushlist.txt', None), 'Teamboss': ('challenge/seasonboss/seasonlist.txt', 'ActID'),
    'Worldboss': ('challenge/worldboss/worldbosslist.txt', 'ActID'),
}
FUNC_LINKED.update({'Dark': ('dlc/darkzone/activity/darkzone.txt', None),
                    'Repression': ('dlc/Repression/opentime.txt', None)})
HUB_CALLS = {'Refresh': r'DLC_Chapter\.GetChapterCfg\((\d+)\)', 'Dark': r'DarkZone\.tbTimeConf\[(\d+)\]',
             'Repression': r'Repression_Chapter\.tbActivity\[(\d+)\]', 'Richmen': r'ChessLogic\.tbTimeConf\[(\d+)\]'}
HUB_FOLDER = {'Dlc23Main': 'Dlc12Main'}
HUB_SCRIPTS = os.path.join(HERE, '..', '..', 'research', 'gamedata', 'v36', 'Game', 'Content', 'Script', 'UMG')
DAY = 86400
DATE = re.compile(r'(?<!\d)(20[2-3]\d[01]\d[0-3]\d[0-2]\d[0-5]\d)(?!\d)')
END_COLS = {'endtime', 'offendtime', 'closeendtime', 'popendtime', 'closetime', 'buyendtime', 'saleoffendtime',
            'showendtime', 'end', 'awardendtime', 'noticeendtime', 'awardtime', 'rewardtime'}
OWN_WINDOW_ONLY = ('gacha/',)
UNLOCK_AT = ('level_region_control.txt',)
ROTATING = {'challenge/bosspvp/boss_challenge.txt', 'challenge/climbtower/climb_tower_time.txt'}
SHUTDOWN_LO, SHUTDOWN_HI, SHUTDOWN_END = '202611010000', '202801010000', '202612310400'
SKIP_COLS = re.compile(r'(?i)^(condition.*|checkex|limittime|timlyteamrule)$')

def ts(s):
    return clock.parse(s)

def stamp(t):
    return clock.stamp(t)

def read_text(raw):
    text = raw.decode('utf-8-sig', errors='replace')
    nl = '\r\n' if '\r\n' in text else '\n'
    return raw.startswith(b'\xef\xbb\xbf'), nl, text.split(nl)

def base_tables(settings, game):
    """{rel path: raw bytes}: the extracted Settings tables, replaced by the versions in Snowpeak's other mod paks."""
    out = {}
    for root, _, files in os.walk(settings):
        rel_root = os.path.relpath(root, settings).replace(os.sep, '/')
        if rel_root.startswith(('all_language', 'language', 'questionnaire')):   # surveys stay closed
            continue
        for f in files:
            if f.endswith('.txt'):
                rel = (rel_root + '/' + f).lstrip('./') if rel_root != '.' else f
                out[rel] = os.path.join(root, f)
    from sbpak import Pak
    for pak in sorted(glob.glob(os.path.join(game, 'Game', 'Content', 'Paks', 'mods', 'Patch_Snowpeak_*_P.pak'))):
        if os.path.basename(pak) == PAK_NAME:
            continue
        try:
            p = Pak(pak)
        except (Exception, SystemExit):
            continue
        for k in p.entries:
            full = (p.mount + k).replace('../../../', '')
            if full.startswith('Game/Content/Settings/') and k.endswith('.txt'):
                out[full[len('Game/Content/Settings/'):]] = (p, k)
    return out

def load(src):
    if isinstance(src, tuple):
        return src[0].data(src[1])
    return open(src, 'rb').read()

def event_window(dlc_lines, eid):
    hdr = dlc_lines[1].split('\t')
    for ln in dlc_lines[2:]:
        c = ln.split('\t')
        if c and c[0].strip() == str(eid):
            row = dict(zip(hdr, c))
            def g(k):
                m = DATE.search(row.get(k, ''))
                return ts(m.group(1)) if m else 0
            lo = g('EnterStartTime') or g('StartTime')
            hi = g('CloseEndTime') or g('EndTime')
            return lo, hi
    return None, None

def row_dates(cells, hdr):
    out = []
    for i, c in enumerate(cells):
        name = hdr[i] if i < len(hdr) else ''
        if SKIP_COLS.match(name):
            continue
        out += [t for t in (ts(d) for d in DATE.findall(c)) if t]
    return out

def in_period(dates, lo, hi):
    if not dates:
        return False
    a, b = min(dates), max(dates)
    if b >= ts('209001010000') or b - a > 400 * DAY:
        return False
    if a == b:
        return lo <= a <= hi
    overlap = min(b, hi) - max(a, lo)
    return overlap > 0 and overlap >= min(3 * DAY, (b - a) / 2)

def ends_in_event(dates, lo, hi):
    """A long-running row (over 400 days, e.g. the first chess season) that closed during the event or within two
    weeks after it: it was open while the event ran, so it stays open (only its end moves). Shop and top-up rows
    are left alone."""
    if len(dates) != 2:
        return False
    a, b = min(dates), max(dates)
    return b - a > 400 * DAY and b < ts('209001010000') and lo <= b <= hi + 14 * DAY

def redate_cell(cell, col, early):
    if SKIP_COLS.match(col):
        return cell
    found = DATE.findall(cell)
    if not found:
        return cell
    if col.lower() in END_COLS:
        new = [LATE] * len(found)
    elif len(found) >= 2:
        new = [early] * (len(found) - 1) + [LATE]
    else:
        new = [early]
    it = iter(new)
    return DATE.sub(lambda m: next(it), cell)

def outlives_service(dates):
    if len(dates) < 2:
        return False
    a, b = min(dates), max(dates)
    return b - a > 400 * DAY and ts(SHUTDOWN_LO) <= b < ts(SHUTDOWN_HI)

def extend_end(cells, hdr):
    return [DATE.sub(LATE, c) if (hdr[j] if j < len(hdr) else '').lower() in END_COLS else c for j, c in enumerate(cells)]

def write_out(pak, changed):
    os.makedirs(os.path.dirname(pak), exist_ok=True)
    size = write_pak(pak, MOUNT, {rel: data for rel, (data, _) in changed.items()})
    shutil.rmtree(OUT_JSON, ignore_errors=True)
    tmp = os.path.join(DATA, 'cache', 'event_txt')
    shutil.rmtree(tmp, ignore_errors=True)
    for rel, (data, _) in changed.items():
        src = os.path.join(tmp, rel)
        os.makedirs(os.path.dirname(src), exist_ok=True)
        open(src, 'wb').write(data)
        convert_tables.convert(src, os.path.join(OUT_JSON, rel[:-4] + '.json'))
    shutil.rmtree(tmp, ignore_errors=True)
    print(f'wrote {pak} ({size} bytes) and {OUT_JSON}')

def later_years(rel, lines, hdr):
    """Yearly birthday letters (riki/wishmail, one row per year) for the years after the service, copied from the
    generic 2025 letter. Returns the number of rows added."""
    if rel != 'riki/wishmail.txt' or not all(c in hdr for c in ('Id', 'Time', 'EndTime')):
        return 0
    rows = {ln.split('\t')[0].strip(): ln.split('\t') for ln in lines[2:] if ln.strip()}
    base = rows.get('2025')
    if not base:
        return 0
    tail = []
    while lines and not lines[-1].strip():
        tail.append(lines.pop())
    n = 0
    for y in range(2027, 2051):
        if str(y) in rows:
            continue
        new = list(base) + [''] * (len(hdr) - len(base))
        new[hdr.index('Id')], new[hdr.index('Time')], new[hdr.index('EndTime')] = str(y), f'[{y}01010000]', f'[{y + 1}01010000]'
        lines.append('\t'.join(new)); n += 1
    lines.extend(tail)
    return n

def permanent_only(tables):
    changed = {}
    for rel, src in sorted(tables.items()):
        raw = load(src)
        if not DATE.search(raw.decode('utf-8', 'ignore')):
            continue
        bom, nl, lines = read_text(raw)
        if len(lines) < 3 or not lines[0].startswith('xxx_'):
            continue
        hdr, n = lines[1].split('\t'), 0
        for i in range(2, len(lines)):
            cells = lines[i].split('\t')
            if outlives_service(row_dates(cells, hdr)):
                new = extend_end(cells, hdr)
                if new != cells:
                    lines[i] = '\t'.join(new); n += 1
        n += later_years(rel, lines, hdr)
        if n:
            changed[rel] = ((b'\xef\xbb\xbf' if bom else b'') + nl.join(lines).encode('utf-8'), n)
    return changed

def func_ids(dhdr, erow):
    """{feature: config id} of the event's hub buttons: DlcFuncConfId, else the hub script's FunConfigID table (where
    Rogue is the bag roguelike; in DlcFuncConfId it is a Rogue3D season)."""
    ids = {}
    if 'DlcFuncConfId' in dhdr and dhdr.index('DlcFuncConfId') < len(erow):
        ids.update({k: int(v) for k, v in re.findall(r'(\w+)\s*=\s*(\d+)', erow[dhdr.index('DlcFuncConfId')])})
    ui = erow[dhdr.index('MainUI')] if 'MainUI' in dhdr and dhdr.index('MainUI') < len(erow) else ''
    m = re.match(r'Dlc(\d+)Main', HUB_FOLDER.get(ui.strip(), ui.strip()))
    folder = os.path.join(HUB_SCRIPTS, f'Dlc{m.group(1)}') if m else ''
    for f in (sorted(os.listdir(folder)) if folder and os.path.isdir(folder) else []):
        if f.startswith('umg_') and 'main' in f:
            src = open(os.path.join(folder, f), encoding='utf-8', errors='ignore').read()
            blk = re.search(r'FunConfigID\s*=\s*\{(.*?)\n\}', src, re.S)
            if blk:
                for k, v in re.findall(r'(\w+)\s*=\s*(\d+)', re.sub(r'--[^\n]*', '', blk.group(1))):
                    ids.setdefault('Bagrogue' if k == 'Rogue' else k, int(v))
            for k, pat in HUB_CALLS.items():
                for v in re.findall(pat, src):
                    ids.setdefault(f'{k}#{v}', int(v))
    return ids

def best_overlap_row(lines, lo, hi):
    hdr = lines[1].split('\t'); best, best_ov = None, 0
    for i, ln in enumerate(lines[2:], 2):
        ds = row_dates(ln.split('\t'), hdr)
        if ds:
            ov = min(max(ds), hi) - max(min(ds), lo)
            if ov > best_ov:
                best, best_ov = i, ov
    return best

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--settings', required=True)
    ap.add_argument('--game', required=True)
    ap.add_argument('--event', default=None, help='event id, or off (default: data/event.json)')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    if 'work' not in os.path.abspath(a.game).lower().replace('\\', '/').split('/'):
        sys.exit('refusing: install only into a run copy under a "work" folder, never the original game')
    pak = os.path.join(a.game, 'Game', 'Content', 'Paks', 'mods', PAK_NAME)

    sel = {}
    try:
        sel = json.load(open(os.path.join(DATA, 'event.json'), encoding='utf-8'))
    except (OSError, ValueError):
        pass
    eid = a.event if a.event is not None else sel.get('event')
    if str(eid).lower() in ('off', 'none', '0', '') or eid is None or sel.get('date') and a.event is None:
        changed = permanent_only(base_tables(a.settings, a.game))
        print(f'no event: only permanent modes extended past the service ({sum(n for _, n in changed.values())} rows)')
        for rel, (_, n) in sorted(changed.items()):
            print(f'  {n:4} {rel}')
        if a.dry_run:
            return
        if changed:
            write_out(pak, changed)
        else:
            if os.path.exists(pak):
                os.remove(pak)
            shutil.rmtree(OUT_JSON, ignore_errors=True)
        return
    eid = int(eid)
    since = sel.get('since') or clock.parse(time.strftime('%Y-%m-%d', clock.local(time.time()))) - DAY
    early = stamp(int(since))
    if not sel.get('since') and a.event is None and not a.dry_run:    # remember it, so the event's day 1 stays put
        sel['since'] = int(since)
        json.dump(sel, open(os.path.join(DATA, 'event.json'), 'w', encoding='utf-8'), indent=1)

    tables = base_tables(a.settings, a.game)
    if 'dlc/dlc_activities.txt' not in tables:
        sys.exit('dlc/dlc_activities.txt not found in ' + a.settings)
    bom, nl, dlc = read_text(load(tables['dlc/dlc_activities.txt']))
    lo, hi = event_window(dlc, eid)
    if not lo:
        sys.exit(f'event {eid} not found in dlc/dlc_activities')
    starts = [event_window(dlc, l.split('\t')[0].strip())[0] for l in dlc[2:] if l.split('\t')[0].strip().isdigit()]
    own_hi = hi
    if lo == max(s for s in starts if s):
        hi = max(hi, ts(SHUTDOWN_END))

    dhdr = dlc[1].split('\t')
    erow = next((l.split('\t') for l in dlc[2:] if l.split('\t')[0].strip() == str(eid)), [])
    linked, linked_col = {}, {}
    for colname, rel in LINKED.items():
        if colname in dhdr and dhdr.index(colname) < len(erow):
            linked.setdefault(rel, set()).update(re.findall(r'\d+', erow[dhdr.index(colname)]))
    for k, v in func_ids(dhdr, erow).items():
        k = k.split('#')[0]
        if k in FUNC_LINKED and v:
            rel, col = FUNC_LINKED[k]
            if col:
                linked_col.setdefault(rel, (col, set()))[1].add(str(v))
            else:
                linked.setdefault(rel, set()).add(str(v))

    changed, rows_total = {}, 0
    for rel, src in sorted(tables.items()):
        raw = load(src)
        if not DATE.search(raw.decode('utf-8', 'ignore')):
            continue
        bom, nl, lines = read_text(raw)
        if len(lines) < 3 or not lines[0].startswith('xxx_'):
            continue
        hdr = lines[1].split('\t')
        if rel in ROTATING or rel.endswith(UNLOCK_AT):
            continue
        t_hi = own_hi if rel.startswith(OWN_WINDOW_ONLY) else hi
        only = None
        if rel == 'dlc/dlc_activities.txt':
            only = {i for i, ln in enumerate(lines) if ln.split('\t')[0].strip() == str(eid)}
        elif rel == 'battlepass/timelist.txt':       # one season: the one most inside the event (every Coverage row of it)
            best = best_overlap_row(lines, lo, own_hi)
            sid = lines[best].split('\t')[0].strip() if best else None
            only = {i for i, ln in enumerate(lines) if i >= 2 and sid and ln.split('\t')[0].strip() == sid}
        elif rel in BY_DLC_ID and BY_DLC_ID[rel] in hdr:
            col = hdr.index(BY_DLC_ID[rel])
            mine = {i for i, ln in enumerate(lines) if i >= 2 and (ln.split('\t') + [''] * col)[col].strip() == str(eid)}
            only = mine or None
        n = 0
        for i in range(2, len(lines)):
            cells = lines[i].split('\t')
            if outlives_service(row_dates(cells, hdr)):
                new = extend_end(cells, hdr)
            elif only is not None and i not in only:
                continue
            elif only is None and not rel.startswith(('purchase/', 'activity/')) and ends_in_event(row_dates(cells, hdr), lo, t_hi):
                new = [DATE.sub(LATE, c) if (hdr[j] if j < len(hdr) else '').lower() in END_COLS else c
                       for j, c in enumerate(cells)]
            elif only is None and not in_period(row_dates(cells, hdr), lo, t_hi) and cells[0].strip() not in linked.get(rel, ()) \
                    and not (rel in linked_col and linked_col[rel][0] in hdr
                             and (cells + [''] * len(hdr))[hdr.index(linked_col[rel][0])].strip() in linked_col[rel][1]):
                continue
            else:
                new = [redate_cell(c, hdr[j] if j < len(hdr) else '', early) for j, c in enumerate(cells)]
            if new != cells:
                lines[i] = '\t'.join(new); n += 1
        if rel == 'dlc/dlc_mission_time.txt' and n:
            # the client loads only quest groups newer than the newest group that ended 50+ days ago
            # (Achievement_DLC.lua LoadTimeConf nMaxLoadId): later groups of other events must not count as ended,
            # so they get a start and end in 2099 (loaded, never open)
            ours = {ln.split('\t')[0].strip() for ln in lines[2:] if LATE in ln}
            low = min(int(g) for g in ours if g.isdigit())
            for i in range(2, len(lines)):
                c = lines[i].split('\t')
                if c[0].strip().isdigit() and int(c[0]) > low and c[0].strip() not in ours:
                    lines[i] = DATE.sub(LATE, lines[i])
        n += later_years(rel, lines, hdr)
        if n:
            changed[rel] = ((b'\xef\xbb\xbf' if bom else b'') + nl.join(lines).encode('utf-8'), n)
            rows_total += n

    print(f'event {eid} ({stamp(lo)}..{stamp(hi)}): {rows_total} rows in {len(changed)} tables open from {early} to {LATE}')
    for rel, (_, n) in sorted(changed.items(), key=lambda x: -x[1][1]):
        print(f'  {n:4} {rel}')
    if a.dry_run:
        return
    write_out(pak, changed)

if __name__ == '__main__':
    main()
