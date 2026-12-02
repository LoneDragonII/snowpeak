"""Safety mod pak for the run copy: it can never reach the official game servers, even when started by mistake
without Snowpeak.

The client finds its game server through the server-list addresses in Startup/Settings/servers.txt
(every official one). This pak replaces every
https server-list address with https://snowpeak-serverlist.invalid: ".invalid" never resolves on the internet
(RFC 2606), so a run copy started directly finds no server at all. Under Snowpeak the game's web requests go through
the local responder (server/sdk_addon.py), which answers any *serverlist* host with the local game server.

usage: python tools/build_offline_pak.py --game <run copy, e.g. work/v36_run>
  reads Startup/Settings/servers.txt from that copy's own paks; writes
  <game>/Game/Content/Paks/mods/Patch_Snowpeak_Offline-Universal_89_P.pak
"""
import argparse, glob, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', '..', 'research', 'tools'))
from pakwriter import write_pak

PAK_NAME = 'Patch_Snowpeak_Offline-Universal_89_P.pak'
SAFE = 'https://snowpeak-serverlist.invalid'
TARGET = 'Game/Content/Startup/Settings/servers.txt'

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--game', required=True)
    a = ap.parse_args()
    if 'work' not in os.path.abspath(a.game).lower().replace('\\', '/').split('/'):
        sys.exit('refusing: install only into a run copy under a "work" folder, never the original game')
    from sbpak import Pak
    data = None
    def order(p):
        m = re.search(r'_(\d+)_P\.pak$', p)
        return (1, int(m.group(1))) if m else (0, 0)
    for f in sorted(glob.glob(os.path.join(a.game, 'Game', 'Content', 'Paks', '*.pak')), key=order):
        try:
            p = Pak(f)
        except (Exception, SystemExit):
            continue
        mount = p.mount.replace('../../../', '')
        for k in p.entries:
            if (mount + k).lower() == TARGET.lower():
                data = p.data(k)                    # the latest patch wins
    if data is None:
        sys.exit(f'{TARGET} not found in the game paks')
    text = data.decode('utf-8-sig')
    new, n = re.subn(r'https://[A-Za-z0-9.-]*serverlist[A-Za-z0-9.-]*', SAFE, text)
    if not n:
        sys.exit('no server-list address found in servers.txt (different game version?)')
    out = (b'\xef\xbb\xbf' if data.startswith(b'\xef\xbb\xbf') else b'') + new.encode('utf-8')
    pak = os.path.join(a.game, 'Game', 'Content', 'Paks', 'mods', PAK_NAME)
    os.makedirs(os.path.dirname(pak), exist_ok=True)
    size = write_pak(pak, '../../../Game/Content/Startup/Settings/', {'servers.txt': out})
    assert Pak(pak).data('servers.txt') == out
    print(f'wrote {pak} ({size} bytes): {n} official server-list addresses replaced by {SAFE}')

if __name__ == '__main__':
    main()
