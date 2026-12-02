"""The names the game itself uses for its login SDK hosts, its server-list hosts, its channel and its login provider.

Snowpeak's code never spells them out: only their SHA-256 hashes are here. They are read from YOUR OWN game files
(every host-like name and every word in Game.exe, and the hosts in the server-list table Startup/Settings/servers.txt)
and the ones whose hash matches are saved in server/data/names.json (local, never committed). Setup does this
(tools/setup_game.py); Save My Account does it from the game folder you point it at.

  python server/snowpeak/names.py [--game <game folder>]     (default: games/3.6, game or work/v36_run)

Labels: sdk, sdk_data, sdk_data2, sdk_activity, sdk_account (login SDK hosts), serverlist_na/_ea/_eu/_sea (server
lists), channel (the channel word: command line, SDK paths, account names), provider (login provider word).
"""
import glob, hashlib, json, os, re, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
PATH = os.environ.get('SNOWPEAK_NAMES', os.path.join(ROOT, 'server', 'data', 'names.json'))
HASHES = {
    'sdk': '974e1a3220ae5b695f9647c5a5570e605a60846dc709835e981ae076f9c2ab7d',
    'sdk_data': '2638ab14bad4723dad46192235072f6a3664320ef528d5ffaaee5ab32f9609f0',
    'sdk_data2': 'd8e3e145861273a3d6a612fec3084706ecf09189e0cde2b49dbd534beb9bb45b',
    'sdk_activity': '7363d315fedbd5655c2c6ce5d1f384319bc68308540e286730ddb9ea48b47728',
    'sdk_account': '8e6cfd5352f769bddd6ef85ac7201a903055d520c7529b4a2d4b370d58eeaa07',
    'serverlist_na': '974b6393e83a0d35b8c78424fdf80e20f2ab5b590ff67f16137f404c8bac358c',
    'serverlist_ea': 'f8985db2b62c79337e04753bcb3c91ce68cf467f969963a42d8f38b5c12b6f2e',
    'serverlist_eu': '277e97d0c6a328f9a1b9ba5fc438712009b4614017e0163709b297793aec1c49',
    'serverlist_sea': 'a5bea1b76e0bd394159f49b3a126cc482f408c9731cc81cb2e3035e400ccc001',
    'channel': '66c3ef2dce97000a12ae50ffcf66c67bc3bb5e9033580f7867ba9ec31119097d',
    'provider': '765bc8aae1c71db0b382dd0f90c422b5e0e775279490a3bd041e6a5bc9138527',
}
SDK_HOSTS = ('sdk', 'sdk_data', 'sdk_data2', 'sdk_activity', 'sdk_account')
SERVERLIST_HOSTS = ('serverlist_na', 'serverlist_ea', 'serverlist_eu', 'serverlist_sea')
_cache = None

def _h(s):
    return hashlib.sha256(s.encode()).hexdigest()

def _match(found, tokens):
    want = {v: k for k, v in HASHES.items() if k not in found}
    for t in tokens:
        k = want.get(_h(t))
        if k:
            found[k] = t

def _server_list(game, exe):
    """the hosts in the server-list table, read from the game's own pak (the pak key comes from Game.exe)."""
    paks = os.path.join(game, 'Game', 'Content', 'Paks')
    pak = os.path.join(paks, 'APP_Game_Startup_Settings_0-WindowsNoEditor.pak')
    extracted = os.path.join(ROOT, 'research', 'gamedata', 'v36', 'Game', 'Content', 'Startup', 'Settings', 'servers.txt')
    if os.path.exists(extracted):
        return open(extracted, 'rb').read()
    if not os.path.exists(pak):
        return b''
    sys.path.insert(0, os.path.join(ROOT, 'server', 'tools'))
    sys.path.insert(0, os.path.join(ROOT, 'research', 'tools'))
    import setup_game
    keys = os.path.join(ROOT, 'research', 'gamedata')
    tmp = None
    if not os.path.exists(os.path.join(keys, 'aes_master.txt')):
        master = setup_game.find_master(exe, os.path.join(paks, 'PAK_Game_Settings_0-WindowsNoEditor.pak'))
        if not master:
            return b''
        tmp = keys = tempfile.mkdtemp()
        open(os.path.join(tmp, 'aes_master.txt'), 'w').write(master.hex().upper())
        open(os.path.join(tmp, 'lua_key.txt'), 'w').write('0' * 32)
    os.environ['SNOWPEAK_KEYS'] = keys
    try:
        import importlib
        sbpak = importlib.reload(importlib.import_module('sbpak'))
        p = sbpak.Pak(pak)
        k = next((k for k in p.entries if k.lower().rsplit('/', 1)[-1] == 'servers.txt'), None)
        return p.data(k) if k else b''
    except (Exception, SystemExit):
        return b''
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)

def default_game():
    for d in ('games/3.6', 'game', 'work/v36_run'):
        p = os.path.join(ROOT, *d.split('/'))
        if os.path.exists(os.path.join(p, 'Game', 'Binaries', 'Win64', 'Game.exe')):
            return p
    return None

def derive(game=None, path=PATH):
    """find every name in the game folder's own files and save them; returns {label: name}."""
    game = game or default_game()
    if not game:
        raise SystemExit('names: no game folder found (put the game in games\\3.6)')
    exe = open(os.path.join(game, 'Game', 'Binaries', 'Win64', 'Game.exe'), 'rb').read()
    found = {}
    low = exe.lower()
    _match(found, {m.group().decode() for m in re.finditer(rb'[a-z0-9-]{2,40}(?:\.[a-z0-9-]{2,40}){1,4}', low)})
    _match(found, {m.group().decode() for m in re.finditer(rb'[a-z]{4,12}', low)})
    table = _server_list(game, exe).decode('utf-8', 'replace').lower()
    _match(found, set(re.findall(r'[a-z0-9-]{2,60}(?:\.[a-z0-9-]{2,60}){1,4}', table)))
    missing = sorted(set(HASHES) - set(found))
    if missing:
        raise SystemExit('names: not found in your game files: ' + ', '.join(missing) + ' (is this the final 3.6 client?)')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(found, open(path, 'w', encoding='utf-8'), indent=1)
    return found

def load():
    global _cache
    if _cache is None:
        try:
            _cache = json.load(open(PATH, encoding='utf-8'))
        except (OSError, ValueError):
            _cache = derive()
    return _cache

def get(label):
    return load()[label]

if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--game')
    a = ap.parse_args()
    n = derive(a.game)
    print(f'names: {len(n)} of {len(HASHES)} found in your game files, saved to {PATH}')
