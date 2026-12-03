"""One-time setup from YOUR OWN game files: everything Snowpeak needs, nothing downloaded from anyone.

usage: python server/tools/setup_game.py [--game <your game folder>] [--force]
  --game defaults to <repo>/games/3.6 (the folder that contains Game\\ and Engine\\); the older <repo>/game still works.
Steps (each skipped when already done; progress lines start with "STEP"):
  1. check the game folder (final 3.6 client)
  2. find the two keys in your own Game.exe: the pak master key (built by 8 mov instructions, checked against a pak
     index) and the Lua script key (a 32-character UTF-16 string, checked by decrypting a script); and the game's
     host names (snowpeak/names.py: only their hashes are in Snowpeak's code)
  3. make the run copy work/v36_run as hard links (no extra disk space; your game folder is never changed)
  4. extract the Settings tables and the Lua scripts (base paks, then the official patches in order)
  5. convert the tables to JSON for the server
  6. build the mod paks into the run copy: safety (the run copy can never find an official server, even when started
     without Snowpeak), mall and gacha (the art pak is rebuilt at every launch)
  7. the launcher's event pictures (each event's banner, tools/build_event_art.py) into server/data/event_art
Everything it writes stays on this PC (research/, work/, server/data/): never commit or share it.
"""
import argparse, glob, hashlib, json, os, re, shutil, struct, subprocess, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
KEYS = os.path.join(ROOT, 'research', 'gamedata')
EXTRACT = os.path.join(ROOT, 'research', 'gamedata', 'v36')
JSON = os.path.join(ROOT, 'research', 'gamedata', 'v36_json')
RUN = os.path.join(ROOT, 'work', 'v36_run')
STATE = os.path.join(ROOT, 'server', 'data', 'setup.json')
PY = sys.executable

def step(n, msg):
    print(f'STEP {n}/7 {msg}', flush=True)

def aes(key, data, enc=False):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    c = Cipher(algorithms.AES(key), modes.ECB())
    return (c.encryptor() if enc else c.decryptor()).update(data)

def pak_index_block(pak):
    size = os.path.getsize(pak)
    with open(pak, 'rb') as f:
        f.seek(size - 400); tail = f.read()
        i = tail.rfind(struct.pack('<I', 0x5A6F12E1))
        _, off, _ = struct.unpack_from('<IQQ', tail, i + 4)
        f.seek(off ^ 0x1C1D1E1F); return f.read(32)

def pak_key(master, pak):
    stem = os.path.splitext(os.path.basename(pak))[0].lower()
    return aes(master, hashlib.md5(stem.encode()).hexdigest().encode(), enc=True)

def find_master(exe, pak):
    blk = pak_index_block(pak)
    pat = re.compile(rb'\xC7(?:[\x40-\x47][\x00-\xff]|[\x80-\x87][\x00-\xff]{4}|\x44\x24[\x00-\xff]|\x84\x24[\x00-\xff]{4}|\x45[\x00-\xff])(.{4})', re.S)
    imms = [(m.start(), m.group(1)) for m in pat.finditer(exe)]
    for j in range(len(imms) - 7):
        run = imms[j:j + 8]
        if run[-1][0] - run[0][0] > 160:
            continue
        key = b''.join(x[1] for x in run)
        if len(set(key)) >= 16 and aes(pak_key(key, pak), blk)[4:13] == b'../../../':
            return key
    return None

def _texty(b):
    """A decrypted script start: printable text, ASCII or UTF-8 (a cut-off last character is fine)."""
    for cut in range(4):
        try:
            s = b[:len(b) - cut].decode('utf-8')
        except UnicodeDecodeError:
            continue
        return all(c.isprintable() or c in '\t\r\n' for c in s)
    return False

def find_lua_key(exe, blocks):
    """blocks: the first 16 bytes of several encrypted scripts; the key must turn all but one into text."""
    for m in re.finditer(rb'(?<![0-9A-Za-z]\x00)((?:[0-9A-Za-z]\x00){32})(?![0-9A-Za-z]\x00)', exe):
        key = m.group(1)[::2]
        if sum(_texty(aes(key, b)) for b in blocks) >= max(1, len(blocks) - 1):
            return key
    return None

def load(path, default):
    try:
        return json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        return default

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--game', default=next((g for g in (os.path.join(ROOT, 'games', '3.6'), os.path.join(ROOT, 'game'))
                                            if os.path.exists(os.path.join(g, 'Game', 'Binaries', 'Win64', 'Game.exe'))),
                                           os.path.join(ROOT, 'games', '3.6')))
    ap.add_argument('--force', action='store_true', help='redo every step')
    a = ap.parse_args()
    game = os.path.abspath(a.game)
    st = {} if a.force else load(STATE, {})

    # 1. game folder
    step(1, 'checking the game folder')
    exe_path = os.path.join(game, 'Game', 'Binaries', 'Win64', 'Game.exe')
    paks = os.path.join(game, 'Game', 'Content', 'Paks')
    if not os.path.exists(exe_path) and os.path.exists(os.path.join(RUN, 'Game', 'Binaries', 'Win64', 'Game.exe')) \
            and not os.path.exists(game):
        game, exe_path, paks = RUN, os.path.join(RUN, 'Game', 'Binaries', 'Win64', 'Game.exe'), os.path.join(RUN, 'Game', 'Content', 'Paks')
    if os.path.exists(exe_path) and game != RUN and not os.path.isdir(os.path.join(game, 'Engine', 'Content')):
        sys.exit(f'ERROR {game} has Game but no Engine folder: copy the WHOLE game folder (Engine, Game and the files next to them)')
    if not os.path.exists(exe_path):
        sys.exit(f'ERROR no game found: copy your game folder (the one with Game\\ and Engine\\ inside) to {game}')
    exe_id = f'{os.path.getsize(exe_path)}'
    if st.get('exe') and st['exe'] != exe_id:
        print('the game files changed since the last setup: redoing it', flush=True)
        st = {}
    exe = open(exe_path, 'rb').read()

    # 2. keys
    step(2, 'finding the keys in your Game.exe')
    os.makedirs(KEYS, exist_ok=True)
    mpath, lpath = os.path.join(KEYS, 'aes_master.txt'), os.path.join(KEYS, 'lua_key.txt')
    if not (os.path.exists(mpath) and os.path.exists(lpath)) or not st.get('keys'):
        settings_pak = os.path.join(paks, 'PAK_Game_Settings_0-WindowsNoEditor.pak')
        master = find_master(exe, settings_pak)
        if not master:
            sys.exit('ERROR the pak key was not found in Game.exe (is this the final 3.6 client?)')
        # sbpak reads both keys when imported: give it the master key and a placeholder in a temporary folder,
        # so the real key folder is only written once both keys are known
        import importlib, tempfile
        tmpkeys = tempfile.mkdtemp()
        open(os.path.join(tmpkeys, 'aes_master.txt'), 'w').write(master.hex().upper())
        open(os.path.join(tmpkeys, 'lua_key.txt'), 'w').write('0' * 32)
        os.environ['SNOWPEAK_KEYS'] = tmpkeys
        sys.path.insert(0, os.path.join(ROOT, 'research', 'tools'))
        sbpak = importlib.import_module('sbpak')
        p = sbpak.Pak(os.path.join(paks, 'PAK_Game_Script_0-WindowsNoEditor.pak'))
        luas = [k for k in p.entries if k.endswith('.lua')][:6]
        lkey = find_lua_key(exe, [p.data(k)[:16] for k in luas])
        shutil.rmtree(tmpkeys, ignore_errors=True)
        if not lkey:
            sys.exit('ERROR the Lua key was not found in Game.exe')
        open(mpath, 'w').write(master.hex().upper())
        open(lpath, 'w').write(lkey.decode())
        st['keys'] = True
    del exe
    sys.path.insert(0, os.path.join(ROOT, 'server'))
    from snowpeak import names
    if not os.path.exists(names.PATH) or a.force:
        names.derive(game)
        print("  the game's host names read from Game.exe and the server-list table (data/names.json)", flush=True)

    # 3. run copy (hard links)
    step(3, 'making the run copy (hard links, no extra space)')
    if os.path.abspath(game) != os.path.abspath(RUN):
        n = 0
        for root, dirs, files in os.walk(game):
            rel = os.path.relpath(root, game)
            if rel.replace('\\', '/').lower().startswith('game/content/paks/mods'):
                continue                              # other people's mods stay out of the run copy
            os.makedirs(os.path.join(RUN, rel), exist_ok=True)
            for f in files:
                src, dst = os.path.join(root, f), os.path.join(RUN, rel, f)
                if not os.path.exists(dst):
                    try:
                        os.link(src, dst)
                    except OSError:
                        shutil.copy2(src, dst)        # different drive: plain copy
                    n += 1
        print(f'  {n} files linked into {RUN}' if n else '  run copy complete', flush=True)
    if not os.path.isdir(os.path.join(RUN, 'Engine', 'Content')):
        sys.exit(f'ERROR the run copy has no Engine folder: copy the WHOLE game folder (Engine, Game and the files next to them) to {game}')

    # 4. extract tables + scripts
    step(4, 'extracting the game tables and scripts')
    if not st.get('extracted'):
        sys.path.insert(0, os.path.join(ROOT, 'research', 'tools'))
        os.environ['SNOWPEAK_KEYS'] = KEYS
        import importlib
        sbpak = importlib.import_module('sbpak')
        importlib.reload(sbpak)
        def order(p):
            m = re.search(r'_(\d+)_P\.pak$', p)
            return (1, int(m.group(1))) if m else (0, 0)
        files = sorted(glob.glob(os.path.join(RUN, 'Game', 'Content', 'Paks', '*.pak')), key=order)
        n = 0
        for f in files:
            if 'Snowpeak' in os.path.basename(f):
                continue
            try:
                pk = sbpak.Pak(f)
            except (Exception, SystemExit):
                continue
            mount = pk.mount.replace('../../../', '')
            for k in pk.entries:
                full = mount + k
                if '/Content/Settings/' not in full and '/Content/Script/' not in full:
                    continue
                try:
                    b = pk.data(k)
                except Exception:
                    continue
                if k.lower().endswith('.lua'):
                    b = sbpak.lua_decrypt(b)
                dst = os.path.join(EXTRACT, *full.split('/'))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                open(dst, 'wb').write(b); n += 1
        print(f'  {n} files extracted', flush=True)
        st['extracted'] = True

    # 5. convert
    step(5, 'converting the tables for the server')
    if not st.get('converted'):
        r = subprocess.run([PY, os.path.join(ROOT, 'server', 'tools', 'convert_tables.py'),
                            os.path.join(EXTRACT, 'Game', 'Content', 'Settings'), JSON], capture_output=True, text=True)
        print('  ' + (r.stdout.strip().splitlines() or [''])[-1], flush=True)
        if r.returncode:
            sys.exit('ERROR converting the tables: ' + r.stderr[-500:])
        st['converted'] = True

    # 6. mod paks
    step(6, 'building the mod paks (safety, mall, gacha)')
    settings = os.path.join(EXTRACT, 'Game', 'Content', 'Settings')
    for tool in ('build_offline_pak.py', 'build_mall_pak.py', 'build_gacha_pak.py'):
        if st.get(tool):
            continue
        args = ['--game', RUN] if tool == 'build_offline_pak.py' else ['--settings', settings, '--game', RUN]
        r = subprocess.run([PY, os.path.join(ROOT, 'server', 'tools', tool)] + args, capture_output=True, text=True,
                           env=dict(os.environ, SNOWPEAK_KEYS=KEYS))
        if r.returncode:
            sys.exit(f'ERROR {tool}: ' + (r.stderr or r.stdout)[-500:])
        print('  ' + (r.stdout.strip().splitlines() or [''])[-1][:160], flush=True)
        st[tool] = True

    step(7, "making the launcher's event pictures")
    r = subprocess.run([PY, os.path.join(ROOT, 'server', 'tools', 'build_event_art.py'), '--settings', settings,
                        '--game', RUN], capture_output=True, text=True, env=dict(os.environ, SNOWPEAK_KEYS=KEYS))
    print('  ' + ((r.stdout or r.stderr).strip().splitlines() or [''])[-1][:160], flush=True)

    st['exe'] = exe_id
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    json.dump(st, open(STATE, 'w', encoding='utf-8'), indent=1)
    print('DONE setup complete', flush=True)

if __name__ == '__main__':
    main()
