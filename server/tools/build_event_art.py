"""Pictures for the launcher's event list, made from YOUR OWN game files (nothing is shipped): every event's lobby
banner (dlc/dlc_activities Icon -> resource/resource -> its texture), the English version where the game has one,
decoded with tools/texture.py and written as server/data/event_art/<event id>.png. Events whose banner is not in the
game get none (the launcher then shows the event's name only). Run by setup and by the launcher when pictures are
missing; quick when they exist (--force redoes them).

usage: python server/tools/build_event_art.py [--game <run copy>] [--settings <extracted Settings>] [--force]
"""
import argparse, glob, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
DATA = os.environ.get('SNOWPEAK_DATA', os.path.join(HERE, '..', 'data'))
OUT = os.path.join(DATA, 'event_art')
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'research', 'tools'))
import texture

def rows(path):
    lines = open(path, encoding='utf-8-sig', errors='replace').read().splitlines()
    hdr = lines[1].split('\t')
    return [dict(zip(hdr, l.split('\t'))) for l in lines[2:] if l.strip()]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--game', default=os.path.join(ROOT, 'work', 'v36_run'))
    ap.add_argument('--settings', default=os.path.join(ROOT, 'research', 'gamedata', 'v36', 'Game', 'Content', 'Settings'))
    ap.add_argument('--force', action='store_true')
    a = ap.parse_args()
    settings = a.settings
    if not os.path.exists(os.path.join(settings, 'dlc', 'dlc_activities.txt')):
        print('event art: no extracted tables yet (run setup first)')
        return
    events = {int(r['ID']): r.get('Icon', '').strip() for r in rows(os.path.join(settings, 'dlc', 'dlc_activities.txt'))
              if r.get('ID', '').strip().isdigit()}
    res = {r['ID'].strip(): r.get('path', '').strip() for r in rows(os.path.join(settings, 'resource', 'resource.txt'))
           if r.get('ID')}
    os.makedirs(OUT, exist_ok=True)
    todo = {e: icon for e, icon in events.items() if a.force or not os.path.exists(os.path.join(OUT, f'{e}.png'))}
    if not todo:
        print(f'event art: all {len(events)} pictures present')
        return
    names = {}
    for e, icon in todo.items():
        path = res.get(icon, '')
        if path:
            names[e] = path.split('.')[0].split('/')[-1].lower()
    import sbpak
    found = {}
    paks = sorted(glob.glob(os.path.join(a.game, 'Game', 'Content', 'Paks', '*.pak')) +
                  glob.glob(os.path.join(a.game, 'Game', 'Content', 'Paks', 'mods', 'Patch_Snowpeak_*.pak')))
    wanted = set(names.values())
    for f in paks:
        try:
            p = sbpak.Pak(f)
        except (Exception, SystemExit):
            continue
        for k in p.entries:
            if not k.lower().endswith('.uexp'):
                continue
            stem = k.rsplit('/', 1)[-1][:-5].lower()
            if stem in wanted:
                rank = 0 if '/us/' in k.lower() else 1 if '/localization/' in k.lower() else 2
                if stem not in found or rank < found[stem][0]:
                    found[stem] = (rank, p, k)
    made = 0
    for e, stem in sorted(names.items()):
        hit = found.get(stem)
        if not hit:
            continue
        try:
            mips = texture.find_mips(hit[1].data(hit[2]))
            if not mips:
                continue
            w, h, fmt, data = mips[0]
            open(os.path.join(OUT, f'{e}.png'), 'wb').write(texture.png(w, h, texture.decode(w, h, fmt, data)))
            made += 1
        except Exception as ex:
            print(f'  event {e}: {ex!r}')
    print(f'event art: {made} pictures made in {OUT} ({len(todo) - made} events without a banner)')

if __name__ == '__main__':
    main()
