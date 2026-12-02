"""Build the Snowpeak voice pak: the original voice actors' lines, from YOUR OWN copy of version 1.4.

The English cast and 13 Chinese voices were replaced after 1.4 (English: every character; Chinese: characters
1-6, 8, 11-14 and 17). 1.4's sound packages still hold each
character's base voice set and early story lines (Chinese ~5,100 lines, English ~4,150). Voice lines are loose
.wem files (Game/Content/Wwise/Windows/<language>/<id>.wem), so this pak puts the 1.4 recording under the 3.6 file
name of the same line (same id, or the same line name when the id changed). Lines added after 1.4 keep the new voice.
Japanese and Korean were not recast and are left alone.

Modes (the launcher's Voices choice, data/voice.json): new = no pak; original = every line 1.4 has, old actor;
mixed = a random pick per line, new each start (share = chance of the old actor, default 0.5).
The list of lines is worked out once and cached in data/cache/voice_index.json (it reads ~2 GB of sound packages).

usage: python tools/build_voice_pak.py --old <1.4 game folder> --game <run copy> [--mode original|mixed|new]
       [--share 0.5] [--langs Chinese,English(US)] [--dry-run]
  writes <game>/Game/Content/Paks/mods/Patch_Snowpeak_Voice-Universal_94_P.pak (mode new removes it)
"""
import argparse, glob, hashlib, json, os, random, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', '..', 'research', 'tools'))
from pakwriter import write_pak

PAK_NAME = 'Patch_Snowpeak_Voice-Universal_94_P.pak'
MOUNT = '../../../Game/Content/Wwise/Windows/'
DATA = os.environ.get('SNOWPEAK_DATA', os.path.join(HERE, '..', 'data'))
INDEX = os.path.join(DATA, 'cache', 'voice_index.json')
LANGS = ('Chinese', 'English(US)')

def order(p):
    m = re.search(r'_(\d+)_P\.pak$', p)
    return (1, int(m.group(1))) if m else (0, 0)

def scan(game):
    """{(lang, id): (pak path, key)} of voice .wem files and {(lang, line name): id} from the bank .txt files."""
    from sbpak import Pak
    wems, names = {}, {}
    for f in sorted(glob.glob(os.path.join(game, 'Game', 'Content', 'Paks', '*Wwise*.pak')), key=order):
        try:
            p = Pak(f)
        except (Exception, SystemExit):
            continue
        for k in p.entries:
            parts = (p.mount + k).replace('../../../', '').split('/')
            lang = parts[-2]
            if lang not in LANGS:
                continue
            if k.endswith('.wem'):
                wems[(lang, parts[-1][:-4])] = (f, k)
            elif k.endswith('.txt'):
                for line in p.data(k).decode('utf-8', 'ignore').splitlines():
                    c = line.split('\t')
                    if len(c) > 5 and c[1].strip().isdigit() and c[4].strip().endswith('.wem'):
                        names[(lang, c[2].strip())] = c[1].strip()
    return wems, names

def build_index(old, game):
    from sbpak import Pak
    paks = {}
    def data(src):
        if src[0] not in paks:
            paks[src[0]] = Pak(src[0])
        return paks[src[0]].data(src[1])
    ow, on = scan(old)
    nw, nn = scan(game)
    by_old_id = {v: k for k, v in on.items()}            # (lang, id) -> line name in 1.4
    out = []
    for (lang, oid), src in ow.items():
        nid = oid if (lang, oid) in nw else nn.get((lang, (by_old_id.get((lang, oid)) or ('', ''))[1]))
        if not nid or (lang, nid) not in nw:
            continue
        a, b = data(src), data(nw[(lang, nid)])
        if hashlib.md5(a).digest() != hashlib.md5(b).digest():
            out.append([lang, nid, os.path.basename(src[0]), src[1]])
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--old', required=True, help='your 1.4 game folder (contains Game\\Content\\Paks)')
    ap.add_argument('--game', required=True, help='run copy (work\\v36_run)')
    ap.add_argument('--mode', default=None, choices=('original', 'mixed', 'new'), help='default: data/voice.json')
    ap.add_argument('--share', type=float, default=None, help='mixed: chance of the old actor per line (0..1)')
    ap.add_argument('--langs', default=','.join(LANGS))
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    if 'work' not in os.path.abspath(a.game).lower().replace('\\', '/').split('/'):
        sys.exit('refusing: install only into a run copy under a "work" folder, never the original game')
    try:
        cfg = json.load(open(os.path.join(DATA, 'voice.json'), encoding='utf-8'))
    except (OSError, ValueError):
        cfg = {}
    mode = a.mode or cfg.get('mode') or 'new'
    share = a.share if a.share is not None else float(cfg.get('share', 0.5))
    langs = set(a.langs.split(','))
    pak = os.path.join(a.game, 'Game', 'Content', 'Paks', 'mods', PAK_NAME)
    if mode == 'new':
        if os.path.exists(pak) and not a.dry_run:
            os.remove(pak)
        print('voices: new (as in 3.6), voice pak removed'); return

    stamp = [os.path.getsize(f) for f in sorted(glob.glob(os.path.join(a.old, 'Game', 'Content', 'Paks', '*Wwise*.pak')))]
    idx = None
    try:
        c = json.load(open(INDEX, encoding='utf-8'))
        if c.get('stamp') == stamp:
            idx = c['lines']
    except (OSError, ValueError):
        pass
    if idx is None:
        print('first time: comparing the 1.4 and 3.6 voice lines (a few minutes)...', flush=True)
        idx = build_index(a.old, a.game)
        os.makedirs(os.path.dirname(INDEX), exist_ok=True)
        json.dump({'stamp': stamp, 'lines': idx}, open(INDEX, 'w', encoding='utf-8'))
    pick = [x for x in idx if x[0] in langs]
    if mode == 'mixed':
        rng = random.Random()
        pick = [x for x in pick if rng.random() < share]
    from sbpak import Pak
    paks, files = {}, {}
    for lang, nid, pak_name, key in pick:
        f = os.path.join(a.old, 'Game', 'Content', 'Paks', pak_name)
        if f not in paks:
            paks[f] = Pak(f)
        files[f'{lang}/{nid}.wem'] = paks[f].data(key)
    per = {l: sum(1 for x in pick if x[0] == l) for l in langs}
    print(f'voices: {mode}' + (f' ({share:.0%} old)' if mode == 'mixed' else '') + ': ' +
          ', '.join(f'{l} {n} original lines' for l, n in sorted(per.items())) + f' (of {len(idx)} that differ)')
    if a.dry_run or not files:
        return
    os.makedirs(os.path.dirname(pak), exist_ok=True)
    size = write_pak(pak, MOUNT, files)
    print(f'wrote {pak} ({size // 1048576} MB, {len(files)} lines)')

if __name__ == '__main__':
    main()
