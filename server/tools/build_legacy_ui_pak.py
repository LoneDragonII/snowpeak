"""Build the Snowpeak legacy events pak: what events 1-4 need that 3.6 deleted, back from YOUR OWN 1.4 copy of the game.

3.6 still has these events' scripts, tables, dialogue text and screen registrations (UI/Config/UIConfig), but most of
their files were deleted before 3.5. The 1.4 build (Steam, 2023-12, the oldest Steam build) still has them.
Per event this pak takes from 1.4 everything listed below that 3.6 lacks, plus every package those files import that
3.6 lacks (found through each package's import table; .uasset or .umap), and nothing that 3.6 has:
  event 1 (1.1): its screens (UI/UMG/DLC1, event-1 Defense, fight HUD and trial screens), its
    pictures (UI/Picture/DLC01, UI/UI/DLC01), the stage files and maps of every event-1 stage and roguelike stage
    (TaskPath / MapID -> map/map MapPath in the 3.6 tables), the story scenes (Blueprints/Plot/Plots/DLC1,
    Plot/ChapterPlots/ChapterDLC01*) and its movies (Movies/**dlc01*: the hub plays m_chapterDLC01_ep02.mp4 on entry);
  events 2-4 (1.2-1.4) the same way: screens, pictures (UI/Picture/DLC0n, UI/UI/DLC0n, UI/UI/DLC0nFight), the
    stage files and maps of their DLC chapters (and event 4's roguelike, dlc/dlc3/rogue2), plots, CG plots, UI
    effects, task preload configs and movies. (Events 2 and 4 also unlock main chapters 11/12, which 3.6 keeps.)
Story backgrounds: the 1.4 story scenes load their pictures by path from UI/Picture/Dialogue/, but 1.4 itself keeps
them in UI/Picture/DLC01/ (a missing picture shows as rainbow noise). Package redirects from the old path to the real
one (PICTURE_MOVES) go to mods/Snowpeak_Redirects.txt; build_art_pak.py (rebuilt at every start) puts them into the
game's DefaultEngine.ini.
Chess fog of war: 3.6 changed the fog master materials (WarOfFog/ChessPlane/M_ChessPlane_Box, _NoBox); on the event-1
board the fog draws as a black box around the view. The 1.4 materials can't come back (their shaders are not in 3.6's
shader library), so Chess/ChessClient.lua hides the fog manager and its effect actors once the fog is set up
(SCRIPT_PATCHES): the board shows without fog of war (the user's choice).
Settings: 3.6 dropped the developers' comment column (Nul) from the chess tables but its chess Lua still reads it from
chess/<module>/grids.txt without a fallback; the 1.4 table (same data plus that column) goes in.
Scripts: a screen names its Lua module in its compiled graph (a null-terminated string constant). 3.6 keeps the
Lua of these screens, except where a 1.4 screen shares a module with a screen 3.6 still has (event 1's Defense screens
use the Defense module of every event) and that module changed since 1.4: such a screen gets the 1.4 script under a
module name of the same length (last three letters -> v14), encrypted like the game's own. LUA_FIXES patch the
calls those scripts make to Defense functions 3.6 (and 1.4) commented out: old events have one fixed difficulty.
EXPERIMENTAL: both builds use unversioned packages of the same engine and 817 UI widgets are byte-identical between
them; remove the pak (--remove) if something misbehaves. Nothing ships with Snowpeak: the files come from your 1.4 copy.

usage: python tools/build_legacy_ui_pak.py --v14 <1.4 game folder> --v36 <3.6 game folder> --settings <extracted 3.6
       Settings> --game <run copy> [--dry-run] [--remove] [--list]
  writes <game>/Game/Content/Paks/mods/Patch_Snowpeak_Legacy-Universal_96_P.pak and mods/Snowpeak_Redirects.txt
"""
import argparse, glob, os, re, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', '..', 'research', 'tools'))
from pakwriter import write_pak

PAK_NAME = 'Patch_Snowpeak_Legacy-Universal_96_P.pak'
MOUNT = '../../../Game/Content/'
SCREENS = re.compile(r'^Game/Content/UI/UMG/(DLC[1-4]/|Defense/.*dlc1|FightDlc1/|Activitytry/umg_activitytrydlc1)', re.I)
EVENTS = (1, 2, 3, 4)
EVENT_DIRS = tuple(d.format(n=n) for n in EVENTS for d in (
    'Game/Content/UI/Picture/DLC0{n}/', 'Game/Content/UI/UI/DLC0{n}/', 'Game/Content/UI/UI/DLC0{n}Fight/',
    'Game/Content/Blueprints/Plot/Plots/DLC{n}/', 'Game/Content/Plot/ChapterPlots/ChapterDLC0{n}',
    'Game/Content/Plot/CgPlot/Dlc{n}_Plots/', 'Game/Content/Effects/UI/e_ui_dlc{n}', 'Game/Content/PreloadConfig/Tasks/Dlc{n}_'))
EVENT_DIRS += ('Game/Content/Maps/chess/dlc01/',)
EVENT_MOVIES = re.compile(r'^Game/Content/Movies/.*dlc0[1-4]', re.I)
ASSET_EXT = ('.uasset', '.umap')
FORCE = re.compile(r'^Game/Content/UI/UMG/Defense/.*dlc1', re.I)
WIDGET_CALL = re.compile(rb'self\.([A-Za-z_][A-Za-z0-9_]*)\s*:')
SETTINGS_V14 = ('Game/Content/Settings/chess/dlc1/grids.txt',)
PICTURE_MOVES = tuple(('UI/Picture/Dialogue/', f'UI/Picture/DLC0{n}/') for n in EVENTS)
REDIRECTS_LIST = 'Snowpeak_Redirects.txt'
NO_FOG = [
    "self.gameMode.FogManager:SetActorHiddenInGame(true)",
    "local fogClass = UE4.UClass.Load('/Game/Materials/ImageEffects/WarOfFog/ChessPlane_effect_bp.ChessPlane_effect_bp_C')",
    "if fogClass then",
    "    local fogActors = UE4.UGameplayStatics.GetAllActorsOfClass(self.gameMode, fogClass)",
    "    for i = 1, fogActors:Length() do fogActors:Get(i):SetActorHiddenInGame(true) end",
    "end",
]
SCRIPT_PATCHES = {
    'Game/Content/Script/Chess/ChessClient.lua': [('self.gameMode.FogManager:InitFog()', NO_FOG)],
}
LUA_FIXES = {
    'UMG.DungeonsDefend.Widgets.uw_defense_difficulty': [
        (b'DefendLogic.ChangeDiff(self.nDiff, function()', b'(DefendLogic.ChangeDiff or function(_, f) f() end)(self.nDiff, function()'),
        (b'ipairs(DefendLogic.tbLevelOrder[self.nId])', b'ipairs((DefendLogic.tbLevelOrder or {})[self.nId] or {})'),
    ],
}
MODULE = re.compile(rb'\x1f(UMG\.[A-Za-z0-9_.]+)\x00')
DELETED = -2 ** 31

def index(game):
    from sbpak import Pak
    def order(p):
        m = re.search(r'_(\d+)_P\.pak$', p)
        return (1, int(m.group(1))) if m else (0, 0)
    out = {}
    for f in sorted(glob.glob(os.path.join(game, 'Game', 'Content', 'Paks', '*.pak')), key=order):
        try:
            p = Pak(f)
        except (Exception, SystemExit):
            continue
        m = p.mount.replace('../../../', '')
        for k, loc in p.entries.items():
            if loc == DELETED:
                out.pop(m + k, None)
            else:
                out[m + k] = (p, k)
    return out

def read_table(settings, rel):
    path = os.path.join(settings, *rel.split('/'))
    if not os.path.exists(path):
        return []
    lines = open(path, encoding='utf-8-sig').read().splitlines()
    if len(lines) < 2:
        return []
    head = lines[1].split('\t')
    return [dict(zip(head, l.split('\t'))) for l in lines[2:] if l.strip()]

def event_paths(settings):
    """Stage files and maps of events 1-4's story/challenge stages (the DLC chapter table is shared by every event,
    column DLCID), event 1's roguelike stages and event 4's (dlc/dlc3/rogue2)."""
    chapters = read_table(settings, 'dlc/dlc1/chapter/chapter.txt')
    ids = set()
    for c in chapters:
        if c.get('DLCID', '').strip() in {str(n) for n in EVENTS}:
            ids |= {int(x) for x in re.findall(r'\d+', c.get('Level', ''))}
    rows = [r for r in read_table(settings, 'dlc/dlc1/chapter/level.txt') if r.get('ID', '').isdigit() and int(r['ID']) in ids]
    rows += read_table(settings, 'dlc/dlc1/rogue/level.txt')
    rows += read_table(settings, 'dlc/dlc3/rogue2/level.txt')
    maps = {r.get('ID'): r.get('MapPath', '') for r in read_table(settings, 'map/map.txt')}
    out = set()
    for r in rows:
        task = (r.get('TaskPath') or '').split('.')[0]
        if task:
            out.add('Game/Content/Blueprints/LevelTask/Tasks/' + task)
        mp = maps.get((r.get('MapID') or '').strip(), '')
        if mp and not mp.startswith('/'):
            out.add('Game/Content/Blueprints/LevelTask/Level/' + mp)
    return out

def _fstring(b, o):
    n = struct.unpack_from('<i', b, o)[0]; o += 4
    if n == 0:
        return '', o
    if n > 0:
        return b[o:o + n - 1].decode('latin-1'), o + n
    return b[o:o - 2 * n - 2].decode('utf-16-le'), o - 2 * n

def package_names(b):
    o = 8 if struct.unpack_from('<i', b, 4)[0] == -4 else 12
    o += 8
    o += 4 + struct.unpack_from('<i', b, o)[0] * 20
    o += 4
    _, o = _fstring(b, o)
    flags, ncount, noff = struct.unpack_from('<Iii', b, o)
    names, p = [], noff
    for _ in range(ncount):
        s, p = _fstring(b, p); p += 4; names.append(s)
    return names

def package_imports(b):
    """Packages a package imports, plus its soft package references (assets it loads by path). An FName is a name
    table entry plus a number: number n > 0 means the suffix _<n-1> (PlotCG_403 = "PlotCG" #404)."""
    o = 8 if struct.unpack_from('<i', b, 4)[0] == -4 else 12
    o += 8
    o += 4 + struct.unpack_from('<i', b, o)[0] * 20
    o += 4
    _, o = _fstring(b, o)
    flags, ncount, noff = struct.unpack_from('<Iii', b, o); o += 12
    if not flags & 0x80000000:
        _, o = _fstring(b, o)
    o += 8
    _, _, icount, ioff, _, scount, soff = struct.unpack_from('<iiiiiii', b, o)
    names, p = [], noff
    for _ in range(ncount):
        s, p = _fstring(b, p); p += 4; names.append(s)
    def fname(i, num):
        return names[i] + (f'_{num - 1}' if num > 0 else '')
    out = []
    for i in range(icount):
        _, _, cn, _, _, on, onum = struct.unpack_from('<iiiiiii', b, ioff + i * 28)
        if names[cn] == 'Package':
            out.append(fname(on, onum))
    if 0 < scount < 100000 and 0 < soff < len(b):
        for i in range(scount):
            n, num = struct.unpack_from('<ii', b, soff + 8 * i)
            if 0 <= n < len(names):
                out.append(fname(n, num))
    return out

def roots(old, settings):
    out = {k for k in old if SCREENS.match(k) and k.endswith(ASSET_EXT)}
    low = {k.lower(): k for k in old}
    for k in old:
        kl = k.lower()
        if kl.endswith(ASSET_EXT) and any(kl.startswith(d.lower()) for d in EVENT_DIRS):
            out.add(k)
    for base in event_paths(settings):
        for ext in ASSET_EXT:
            if (base + ext).lower() in low:
                out.add(low[(base + ext).lower()])
        folder = base.rsplit('/', 1)[0].lower() + '/'
        if '/leveltask/level/' in folder:
            out |= {v for kl, v in low.items() if kl.startswith(folder) and kl.endswith(ASSET_EXT)}
    raw = {k for k in old if EVENT_MOVIES.match(k) and not k.endswith(('.uasset', '.uexp', '.ubulk', '.umap'))}
    return out, raw

def _deps(pak_index, real):
    try:
        return package_imports(pak_index[real][0].data(pak_index[real][1]))
    except (IndexError, ValueError, KeyError, NotImplementedError, struct.error, UnicodeDecodeError):
        return []

def closure(old, new, start):
    """Everything the roots need that 3.6 lacks. Packages 3.6 has are walked too (their 3.6 copy): 3.6 kept some
    event-1 packages (e.g. the chess maps) whose own dependencies it deleted."""
    newl = {k.lower(): k for k in new}
    low = {k.lower(): k for k in old}
    need, missing, seen, stack = set(), set(), set(), list(start)
    while stack:
        f = stack.pop()
        if f.lower() in seen:
            continue
        seen.add(f.lower())
        if f.lower() in newl:
            deps = _deps(new, newl[f.lower()])
        else:
            real = low.get(f.lower())
            if not real:
                missing.add(f)
                continue
            need.add(real)
            deps = _deps(old, real)
        for pkg in deps:
            if not pkg.startswith('/Game/'):
                continue
            base = 'Game/Content/' + pkg[len('/Game/'):].split('.')[0]
            hit = next((base + e for e in ASSET_EXT if (base + e).lower() in newl), None)
            hit = hit or next((base + e for e in ASSET_EXT if (base + e).lower() in low), None)
            stack.append(hit or base + '.uasset')
    return need, missing, seen

def complete_folders(old, new, seen):
    """1.4 assets 3.6 dropped from the environment folders the event's maps and meshes use (materials loaded by path,
    e.g. the event-1 chess board's)."""
    newl = {k.lower() for k in new}
    folders = {f.rsplit('/', 1)[0] + '/' for f in seen if f.startswith('game/content/environment/')}
    return {k for k in old if k.endswith(ASSET_EXT) and k.lower() not in newl and k.lower().rsplit('/', 1)[0] + '/' in folders}

def redirects(old, new):
    """+PackageRedirects for pictures the 1.4 story scenes load by path from a folder they no longer live in."""
    newl = {k.lower() for k in new}
    out, done = [], set()
    for frm, to in PICTURE_MOVES:
        for k in sorted(old):
            if k.startswith('Game/Content/' + to) and k.endswith('.uasset') and '/' not in k[len('Game/Content/' + to):]:
                name = k.rsplit('/', 1)[1][:-7]
                if not name.startswith(('Dialogue_BG', 'PlotCG')) or name.lower() in done:
                    continue
                if ('game/content/' + frm + name + '.uasset').lower() not in newl:
                    done.add(name.lower())
                    out.append(f'+PackageRedirects=(OldName="/Game/{frm}{name}",NewName="/Game/{to}{name}")')
    return out

def lua_path(module):
    return 'Game/Content/Script/' + module.replace('.', '/') + '.lua'

def _lacks_widgets(lua, uasset):
    """Does the 3.6 script call methods on widgets this (1.4) screen does not have?"""
    try:
        names = set(package_names(uasset))
    except (struct.error, UnicodeDecodeError, IndexError):
        return False
    own = set(re.findall(rb'self\.([A-Za-z_][A-Za-z0-9_]*)\s*=', lua))
    used = set(WIDGET_CALL.findall(lua)) - own
    return any(u.decode() not in names for u in used)

def patch_scripts(new, files):
    """3.6 scripts with lines added after an anchor line (same indentation), encrypted like the game's own."""
    from sbpak import LUA_KEY, ecb, lua_decrypt
    for path, edits in SCRIPT_PATCHES.items():
        if path not in new:
            sys.exit(f'{path} not in the 3.6 paks')
        text = lua_decrypt(new[path][0].data(new[path][1])).decode('utf-8')
        nl = chr(13) + chr(10) if chr(13) + chr(10) in text else chr(10)
        for anchor, lines in edits:
            i = text.find(anchor)
            if i < 0:
                sys.exit(f'{path}: anchor {anchor!r} not found (the game changed?)')
            start = text.rfind(nl, 0, i) + len(nl)
            indent = text[start:i]
            end = i + len(anchor)
            text = text[:end] + ''.join(nl + indent + l for l in lines) + text[end:]
        data = text.encode('utf-8')
        n = len(data) - len(data) % 16
        files[path] = ecb(LUA_KEY, data[:n], enc=True) + data[n:]

def rebind(old, new, files):
    """Point legacy screens at their own copy of a 1.4 script when the 3.6 one does not fit them: it calls widgets the
    1.4 screen lacks, or it changed a module shared with screens 3.6 still has."""
    from sbpak import LUA_KEY, ecb, lua_decrypt
    newl = {k.lower(): k for k in new}
    shared = set()
    for k in new:
        if k.endswith('.uexp') and '/UI/' in k:
            try:
                shared |= {m.decode() for m in MODULE.findall(new[k][0].data(new[k][1]))}
            except (IndexError, ValueError, NotImplementedError):
                continue
    out = {}
    for f in list(files):
        if not f.endswith('.uexp'):
            continue
        data = files[f]
        for m in set(MODULE.findall(data)):
            mod = m.decode()
            src, cur = lua_path(mod), newl.get(lua_path(mod).lower())
            if src not in old or not cur:
                continue
            v14 = old[src][0].data(old[src][1])
            for a, b in LUA_FIXES.get(mod, []):
                v14 = v14.replace(a, b)
            lua36 = lua_decrypt(new[cur][0].data(new[cur][1]))
            if v14.replace(b'\r', b'') == lua36.replace(b'\r', b''):
                continue
            if mod not in shared and not _lacks_widgets(lua36, files.get(f[:-5] + '.uasset', b'')):
                continue
            alt = mod[:-3] + 'v14'
            data = data.replace(b'\x1f' + m + b'\x00', b'\x1f' + alt.encode() + b'\x00')
            n = len(v14) - len(v14) % 16
            out[lua_path(alt)] = ecb(LUA_KEY, v14[:n], enc=True) + v14[n:]
            print(f'  script: {f.rsplit("/", 1)[-1][:-5]} -> 1.4 {mod} as {alt}')
        files[f] = data
    files.update(out)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--v14', required=True)
    ap.add_argument('--v36', required=True, help='the 3.6 game folder the run copy was made from')
    ap.add_argument('--settings', required=True, help='extracted 3.6 Settings folder')
    ap.add_argument('--game', required=True, help='run copy (work\\v36_run)')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--remove', action='store_true')
    ap.add_argument('--list', action='store_true', help='print every file put in the pak')
    a = ap.parse_args()
    if 'work' not in os.path.abspath(a.game).lower().replace('\\', '/').split('/'):
        sys.exit('refusing: install only into a run copy under a "work" folder, never the original game')
    pak = os.path.join(a.game, 'Game', 'Content', 'Paks', 'mods', PAK_NAME)
    redirects_list = os.path.join(a.game, 'Game', 'Content', 'Paks', 'mods', REDIRECTS_LIST)
    if a.remove:
        for p in (pak, redirects_list):
            if os.path.exists(p):
                os.remove(p)
        print('legacy events paks removed'); return
    old, new = index(a.v14), index(a.v36)
    have = {k.lower() for k in new}
    start, raw = roots(old, a.settings)
    forced = {k for k in old if FORCE.match(k) and k.endswith(ASSET_EXT)}
    need, missing, seen = closure(old, new, start | forced)
    need |= forced
    extra = complete_folders(old, new, seen)
    if extra - need:
        more, miss2, _ = closure(old, new, extra - need)
        need |= more
        missing |= miss2
    files = {}
    for f in sorted(need):
        base = f.rsplit('.', 1)[0]
        for ext in ('.uasset', '.umap', '.uexp', '.ubulk'):
            if base + ext in old:
                files[base + ext] = old[base + ext][0].data(old[base + ext][1])
    for f in sorted(raw):
        if f.lower() not in have:
            files[f] = old[f][0].data(old[f][1])
    rebind(old, new, files)
    patch_scripts(new, files)
    for f in SETTINGS_V14:
        if f in old:
            files[f] = old[f][0].data(old[f][1])
    moves = redirects(old, new)
    print(f'{len(moves)} picture redirects')
    groups = {}
    for f in files:
        g = '/'.join(f.split('/')[2:4])
        groups[g] = groups.get(g, 0) + len(files[f])
    print(f'{len(need)} packages and {len([f for f in raw if f.lower() not in have])} movies from 1.4 ({len(files)} files, '
          f'{sum(len(v) for v in files.values()) // 1048576} MB); {len(missing)} referenced files exist in neither build')
    for g, size in sorted(groups.items(), key=lambda x: -x[1])[:25]:
        print(f'  {size // 1048576:6} MB  {g}')
    for m in sorted(missing):
        print('  missing:', m)
    if a.list:
        print('\n'.join(sorted(files)))
    if a.dry_run or not files:
        return
    os.makedirs(os.path.dirname(pak), exist_ok=True)
    size = write_pak(pak, MOUNT, {f[len('Game/Content/'):]: d for f, d in files.items()})
    print(f'wrote {pak} ({size} bytes)')
    open(redirects_list, 'w', encoding='utf-8').write(''.join(l + chr(10) for l in moves))
    print(f'wrote {redirects_list} (applied by build_art_pak.py)')

if __name__ == '__main__':
    main()
