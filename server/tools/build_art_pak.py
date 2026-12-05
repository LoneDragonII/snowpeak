"""Build the Snowpeak art mod pak from YOUR OWN game files: every login background and every loading picture.

- Login background: the 3.6 table function/loginscreen.txt lists one scene; the game files contain ~25
  (Plot/CgPlot/Login_Plots/PoltAsset/Scene/login_bgNNN). The client shows the first entry after ID 1
  (client Login/LoginBG.lua), so this pak lists ID 1 plus one chosen scene: random by default (the launcher rebuilds
  the pak before every start, so each start shows another one), or --login N for login_bgNNN.
- Loading pictures: chapter/loading.txt lists 7 pictures of the last event; this pak lists every loading picture of
  the resource table that exists in the game files (with the restore pak, also the event-35 pictures 3.6 dropped).
  With config.json loading_story_cgs (or --story-cgs on) also every story CG (PlotCG_*, ~350), except the censored
  alternates (Iterative/..._a, Localization/); off by default: CGs are framed for the story screen (cropped, zoomed),
  so many look stretched or blurry as loading pictures, and they can show scenes from stories not played yet.
- First picture at launch: the startup widget (Startup/UMG/Widgets/uw_startup_bg) shows one of 3.6's six
  pic_loading_download_039-044, loaded directly at startup (redirects don't reach them); this pak replaces those six
  files with random older download pictures whose names have the same length, renamed in place in the name table
  (the engine does not check the name hashes of cooked packages). They go in their own pak, _101_P, above the
  uncensor mods at _100_P (Xpand's 2D pak carries pic_loading_download_040, which would otherwise win). (every launch another set).
- Startup screen: Startup/Settings/login.txt names one patch's startup picture, login scene and theme (3.6's names
  pic_login_dlc25_01, which 3.6 does not have); this pak picks a random patch's picture (pic_login_dlcNN_01, every patch
  still in the game) with its theme music, and the login scene chosen above.
- Old patches' pictures in the loading rotation (only with config.json loading_old_pictures or --old-pictures on; off by
  default: the lobby loading after login and mission loadings load the picture asynchronously by its package path,
  which these object redirects do not reach, so they showed white, client log "Couldn't find file for package
  .../pic_loading_dlc33_04"): the startup pictures (pic_login_dlcNN_01 of every patch,
  pic_loading_download_NNN, with the restore pak also 3.5's 029-038) have no resource rows. resource.txt itself is
  left alone (the user's uncensor mod overrides it); instead the rows whose loading picture 3.6 deleted and no old build
  has (events 32-34: 36 rows, originals and their unused censored alternates) get an object redirect (an original and its censored _a twin, which the game's amend table swaps in, to the same picture) from their dead path to a startup picture: every patch's picture
  plus a random set of download pictures each start. The redirects go into the game's DefaultEngine.ini
  [CoreRedirects], together with those build_legacy_ui_pak.py lists in mods/Snowpeak_Redirects.txt (this pak owns
  that ini: one file, one pak).
Which files exist is read from the game's pak indexes (research/tools/sbpak.py, your own key).

usage: python tools/build_art_pak.py --settings <extracted Settings dir> --game <run copy> [--login N|random] [--dry-run]
  writes <game>/Game/Content/Paks/mods/Patch_Snowpeak_Art-Universal_92_P.pak and ..._Splash-Universal_101_P.pak. Remove them by deleting those files.
"""
import argparse, glob, os, random, re, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', '..', 'research', 'tools'))
from pakwriter import write_pak

PAK_NAME = 'Patch_Snowpeak_Art-Universal_92_P.pak'
SPLASH_PAK = 'Patch_Snowpeak_Splash-Universal_101_P.pak'
LOGIN_DIR = 'Game/Content/Plot/CgPlot/Login_Plots/PoltAsset/Scene/'
LOGIN_MUSIC = 'BGM|UI|Login'
STARTUP_PIC = 'Game/Content/Startup/UI/Picture/'
REDIRECTS_LIST = 'Snowpeak_Redirects.txt'
SPLASH = tuple(f'pic_loading_download_{n:03d}' for n in range(39, 45))

def read_table(path):
    raw = open(path, 'rb').read()
    text = raw.decode('utf-8-sig')
    nl = '\r\n' if '\r\n' in text else '\n'
    lines = text.split(nl)
    while lines and lines[-1] == '':
        lines.pop()
    return raw.startswith(b'\xef\xbb\xbf'), nl, lines

def write_bytes(bom, nl, lines):
    return (b'\xef\xbb\xbf' if bom else b'') + (nl.join(lines) + nl).encode('utf-8')

BASE = {}
RESTORE_PAK = 'Patch_Snowpeak_Restore-Universal_95_P.pak'

def base_file(game, path):
    """A file of the game's own paks or of the restore pak (3.5 files), by 'Game/...' path, or None."""
    if not BASE:
        from sbpak import Pak
        paks = sorted(glob.glob(os.path.join(game, 'Game', 'Content', 'Paks', '*.pak')))
        paks += glob.glob(os.path.join(game, 'Game', 'Content', 'Paks', 'mods', RESTORE_PAK))
        for p in paks:
            try:
                pk = Pak(p)
            except (Exception, SystemExit):
                continue
            m = pk.mount.replace('../../../', '')
            for k in pk.entries:
                BASE[(m + k).lower()] = (pk, k)
    hit = BASE.get(path.lower())
    return hit[0].data(hit[1]) if hit else None

def engine_ini(base, lines):
    """The game's DefaultEngine.ini with lines added to its [CoreRedirects] section."""
    text = base.decode('utf-8-sig')
    nl = '\r\n' if '\r\n' in text else '\n'
    head = '[CoreRedirects]' + nl
    i = text.find(head)
    if i < 0:
        return (text + nl + head + nl.join(lines) + nl).encode('utf-8')
    i += len(head)
    return (text[:i] + nl.join(lines) + nl + text[i:]).encode('utf-8')

def game_files(game):
    """Every file path in the game's paks, as 'Game/Content/...' (lower case)."""
    from sbpak import Pak
    out = set()
    for p in glob.glob(os.path.join(game, 'Game', 'Content', 'Paks', '*.pak')):
        try:
            pk = Pak(p)
        except (Exception, SystemExit):
            continue
        m = pk.mount.replace('../../../', '')
        out.update((m + k).lower() for k in pk.entries)
    restored = os.path.join(game, 'Game', 'Content', 'Paks', 'mods', 'Snowpeak_Restore_files.txt')
    if os.path.exists(restored):
        out.update(l.strip() for l in open(restored, encoding='utf-8') if l.strip())
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--settings', required=True)
    ap.add_argument('--game', required=True)
    ap.add_argument('--login', default='random', help='random (default) or a login_bg number')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--old-pictures', choices=('on', 'off'), help='old startup pictures in the loading rotation through redirects (default: config.json loading_old_pictures)')
    ap.add_argument('--story-cgs', choices=('on', 'off'), help='story CGs in the loading rotation (default: config.json loading_story_cgs)')
    a = ap.parse_args()
    sys.path.insert(0, os.path.join(HERE, '..'))
    from snowpeak import config
    cgs = a.story_cgs == 'on' if a.story_cgs else bool(config.get('loading_story_cgs'))
    old_pics = a.old_pictures == 'on' if a.old_pictures else bool(config.get('loading_old_pictures'))
    files_in_game = game_files(a.game)

    # ---- login background
    scenes = sorted({int(m.group(1)) for f in files_in_game
                     for m in [re.match(re.escape(LOGIN_DIR.lower()) + r'login_bg(\d+)\.uasset$', f)] if m})
    if not scenes:
        sys.exit('no login scenes found in the game paks')
    n = random.choice(scenes) if a.login == 'random' else int(a.login)
    if n not in scenes:
        sys.exit(f'login_bg{n:03d} is not in the game files; available: {scenes}')
    bom, nl, ll = read_table(os.path.join(a.settings, 'function', 'loginscreen.txt'))
    row1 = next(l for l in ll[2:] if l.split('\t')[0] == '1')
    asset = f"/{LOGIN_DIR.replace('Game/Content/', 'Game/')}login_bg{n:03d}.login_bg{n:03d}"
    login_data = write_bytes(bom, nl, ll[:2] + [row1, f"2\t{{2,'{asset}'}}\t{LOGIN_MUSIC}"])

    # ---- startup screen: one patch's picture and theme music, the chosen login scene
    patches = sorted({int(m.group(1)) for f in files_in_game
                      for m in [re.match(re.escape(STARTUP_PIC.lower()) + r'pic_login_dlc(\d+)_01\.uasset$', f)] if m})
    startup = None
    base_login = base_file(a.game, 'Game/Content/Startup/Settings/login.txt')
    if patches and base_login:
        p = random.choice(patches)
        text = base_login.decode('utf-8-sig')
        snl = '\r\n' if '\r\n' in text else '\n'
        sl = text.split(snl)
        cols = sl[1].split('\t'); ci = {c: i for i, c in enumerate(cols)}
        row = sl[2].split('\t') + [''] * len(cols)
        row = row[:len(cols)]
        row[ci['picture']] = f'/Game/Startup/UI/Picture/pic_login_dlc{p:02d}_01.pic_login_dlc{p:02d}_01'
        if 'picture_a' in ci:
            row[ci['picture_a']] = ''
        row[ci['spine']] = asset
        if 'spine_a' in ci:
            row[ci['spine_a']] = ''
        if f'game/content/startup/music/bgm_dlc{p:02d}_theme.uasset' in files_in_game:
            row[ci['music']] = f'/Game/Startup/Music/BGM_DLC{p:02d}_Theme.BGM_DLC{p:02d}_Theme'
        startup = (p, (snl.join(sl[:2] + ['\t'.join(row)]) + snl).encode('utf-8'))

    # ---- loading pictures
    _, _, rl = read_table(os.path.join(a.settings, 'resource', 'resource.txt'))
    dead = []
    for l in rl[2:]:
        v = l.split('\t')
        if len(v) > 1 and v[0].strip().isdigit() and 'pic_loading' in v[1]:
            path = v[1].split('.')[0]
            if f'game/content/ui/{path}.uasset'.lower() not in files_in_game:
                dead.append((int(v[0]), path))
    names = [m.group(1) for f in sorted(files_in_game)
             for m in [re.match(re.escape(STARTUP_PIC.lower()) + r'(pic_login_dlc\d+_01|pic_loading_download_\d+)\.uasset$', f)] if m]
    logins = [x for x in names if x.startswith('pic_login')]
    downloads = [x for x in names if x.startswith('pic_loading_download') and x not in SPLASH]
    slots = {}
    for rid, path in dead:
        key = path.rsplit('/', 1)[-1]
        slots.setdefault(key[:-2] if key.endswith('_a') else key, []).append((rid, path))
    keys = sorted(slots) if old_pics else []
    chosen = logins + random.sample(downloads, max(0, min(len(downloads), len(keys) - len(logins))))
    redirects, pics = [], []
    for key, name in zip(keys, chosen):
        for rid, path in slots[key]:
            old = path.rsplit('/', 1)[-1]
            redirects.append(f'+ObjectRedirects=(OldName="/Game/UI/{path}.{old}",NewName="/Game/Startup/UI/Picture/{name}.{name}")')
            if not old.endswith('_a'):
                pics.append(rid)
    splash = {}
    pool = [d for d in downloads if len(d) == len(SPLASH[0])]
    random.shuffle(pool)
    targets = list(SPLASH)
    for src in pool:
        if not targets:
            break
        asset, exp = (base_file(a.game, f'{STARTUP_PIC}{src}{e}') for e in ('.uasset', '.uexp'))
        if asset and exp:
            name = targets.pop()
            splash[f'Content/Startup/UI/Picture/{name}.uasset'] = asset.replace(src.encode(), name.encode())
            splash[f'Content/Startup/UI/Picture/{name}.uexp'] = exp
    pics_startup = list(pics)
    for l in rl[2:]:
        v = l.split('\t')
        if len(v) < 2 or not v[0].strip().isdigit() or not ('pic_loading' in v[1] or (cgs and 'PlotCG' in v[1])):
            continue
        path = v[1].split('.')[0]
        if path.startswith(('Iterative/', 'Localization/')) or '/Localization/' in path or path.endswith('_a'):
            continue
        if f'game/content/ui/{path}.uasset'.lower() in files_in_game:
            pics.append(int(v[0]))
    bom, nl, ld = read_table(os.path.join(a.settings, 'chapter', 'loading.txt'))
    cols = ld[1].split('\t'); ci = {c: i for i, c in enumerate(cols)}
    rows = []
    for i, pic in enumerate(sorted(set(pics)), 1):
        r = [''] * len(cols)
        r[ci['ID']], r[ci['Comment']], r[ci['Picture']], r[ci['Rate']] = str(i), str(i), str(pic), '50'
        rows.append('\t'.join(r))
    loading_data = write_bytes(bom, nl, ld[:2] + rows)

    files = {'Content/Settings/function/loginscreen.txt': login_data, 'Content/Settings/chapter/loading.txt': loading_data}
    if startup:
        files['Content/Startup/Settings/login.txt'] = startup[1]
    mods = os.path.join(a.game, 'Game', 'Content', 'Paks', 'mods')
    legacy = os.path.join(mods, REDIRECTS_LIST)
    if os.path.exists(legacy):
        redirects += [l.strip() for l in open(legacy, encoding='utf-8') if l.strip()]
    base_ini = base_file(a.game, 'Game/Config/DefaultEngine.ini')
    if base_ini and redirects:
        files['Config/DefaultEngine.ini'] = engine_ini(base_ini, redirects)
    pak_dir = os.path.join(tempfile.mkdtemp(), 'mods') if a.dry_run else mods
    if not a.dry_run and 'work' not in os.path.abspath(a.game).lower().replace('\\', '/').split('/'):
        sys.exit('refusing: install the art pak only into a run copy under a "work" folder, never the original game')
    os.makedirs(pak_dir, exist_ok=True)
    pak = os.path.join(pak_dir, PAK_NAME)
    size = write_pak(pak, '../../../Game/', files)
    if splash:
        write_pak(os.path.join(pak_dir, SPLASH_PAK), '../../../Game/', splash)
    print(f'{"DRY RUN " if a.dry_run else ""}wrote {pak} ({size} bytes): login background login_bg{n:03d} '
          f'(of {len(scenes)}), startup picture of patch {startup[0] if startup else "-"} (of {len(patches)}), '
          f'{len(rows)} loading pictures ({len(pics_startup)} of them old patches\' startup pictures), {len(redirects)} redirects')

if __name__ == '__main__':
    main()
