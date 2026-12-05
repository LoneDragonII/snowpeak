"""Build the Snowpeak dialogue restore pak: the story lines 3.6 cut, back from YOUR OWN 3.5 copy of the game.

3.6 removed about 600 lines from 43 story/relationship/personal-file episodes (Settings/dialogue/...), changed the
matching translations (Settings/all_language/dialogue/...) and the plot scenes that play them
(Blueprints/Plot/Plots/...). This pak puts them back over 3.6:
  - dialogue tables and their translations: the 3.5 rows (with the 3.5 wording where 3.6 changed a cut line),
    plus any row 3.6 added, in place;
  - the plot scenes of those episodes as they were in 3.5 (same engine version);
  - the 9 loading pictures of event 35 that 3.6 deleted (their resource rows are still in 3.6) and 3.5's startup
    pictures pic_loading_download_029-038; the list of files in the pak goes to mods/Snowpeak_Restore_files.txt so
    build_art_pak.py adds them to the loading rotation.
Only episodes where 3.6 removed lines are touched, and the personal-file and relationship episodes (folders ending in
PF or RM) where 3.6 only reworded lines. Nothing is downloaded and nothing from the game ships with
Snowpeak: the 3.5 files come from your own copy (a full 3.5 install, or the partial download of only these files).

usage: python tools/build_restore_pak.py --v35 <3.5 game folder> --settings <extracted 3.6 Settings> --game <run copy>
       [--dry-run] [--remove]
  writes <game>/Game/Content/Paks/mods/Patch_Snowpeak_Restore-Universal_95_P.pak (delete it, or --remove, to undo)
"""
import argparse, glob, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', '..', 'research', 'tools'))
from pakwriter import write_pak

PAK_NAME = 'Patch_Snowpeak_Restore-Universal_95_P.pak'
LIST_NAME = 'Snowpeak_Restore_files.txt'
PICTURES = ('UI/Picture/Dialogue/pic_loading_dlc35', 'UI/Iterative/Picture/Dialogue/pic_loading_dlc35') + tuple(
    f'Startup/UI/Picture/pic_loading_download_{n:03d}.' for n in range(29, 39))
MOUNT = '../../../Game/Content/'
PRIVATE = re.compile(r'(PF|RM)$')

def pak_files(game, prefixes, skip_mods=True):
    """{'Settings/...' or 'Blueprints/...': (pak, key)} from a game folder's paks; patches (_N_P) win, in order."""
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
        mount = p.mount.replace('../../../', '')
        for k in p.entries:
            full = mount + k
            if full.startswith('Game/Content/'):
                rel = full[len('Game/Content/'):]
                if rel.startswith(prefixes):
                    out[rel] = (p, k)
    return out

def table(raw):
    text = raw.decode('utf-8-sig', errors='replace')
    nl = '\r\n' if '\r\n' in text else '\n'
    lines = [l for l in text.split(nl)]
    while lines and lines[-1] == '':
        lines.pop()
    return raw.startswith(b'\xef\xbb\xbf'), nl, lines

def keyed(lines):
    return [(ln.split('\t')[0], ln) for ln in lines[2:] if ln.strip()]

def merge(old_lines, new_lines):
    """3.5 rows in 3.5 order (3.5 wording), rows only 3.6 has inserted after the row they follow in 3.6.
    Columns are matched by name when 3.6 changed the header. Returns (lines, restored, changed back)."""
    hdr_old, hdr_new = old_lines[1].split('\t'), new_lines[1].split('\t')
    def to_new(ln):
        if hdr_old == hdr_new:
            return ln
        c = dict(zip(hdr_old, ln.split('\t')))
        return '\t'.join(c.get(h, '') for h in hdr_new)
    old, new = keyed(old_lines), keyed(new_lines)
    old_keys, new_map = {k for k, _ in old}, dict(new)
    out = [to_new(ln) for _, ln in old]
    restored = sum(1 for k, _ in old if k not in new_map)
    changed = sum(1 for k, ln in old if k in new_map and to_new(ln) != new_map[k])
    prev = None
    for k, ln in new:                                   # rows 3.6 added
        if k not in old_keys:
            at = next((i + 1 for i, x in enumerate(out) if prev is not None and x.split('\t')[0] == prev), len(out))
            out.insert(at, ln)
        prev = k
    return new_lines[:2] + out, restored, changed

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--v35', required=True, help='your 3.5 game folder (contains Game\\Content\\Paks)')
    ap.add_argument('--settings', required=True, help='extracted 3.6 Settings folder')
    ap.add_argument('--game', required=True, help='run copy (work\\v36_run)')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--remove', action='store_true')
    ap.add_argument('--needed-paks', action='store_true', help='list the 3.5 pak files the restore reads (for a partial download)')
    a = ap.parse_args()
    if 'work' not in os.path.abspath(a.game).lower().replace('\\', '/').split('/'):
        sys.exit('refusing: install only into a run copy under a "work" folder, never the original game')
    pak = os.path.join(a.game, 'Game', 'Content', 'Paks', 'mods', PAK_NAME)
    if a.remove:
        if os.path.exists(pak):
            os.remove(pak)
        lst = os.path.join(os.path.dirname(pak), LIST_NAME)
        if os.path.exists(lst):
            os.remove(lst)
        print('restore pak removed'); return

    old = pak_files(a.v35, ('Settings/dialogue/', 'Settings/all_language/dialogue/', 'Blueprints/Plot/Plots/') + PICTURES)
    if not any(k.startswith('Settings/dialogue/') for k in old):
        sys.exit('no 3.5 dialogue tables found in ' + a.v35)
    files, report, used = {}, [], set()
    for rel in sorted(k for k in old if k.startswith('Settings/dialogue/') and k.endswith('.txt')):
        new_path = os.path.join(a.settings, *rel[len('Settings/'):].split('/'))
        if not os.path.exists(new_path):
            continue
        o_bom, o_nl, o_lines = table(old[rel][0].data(old[rel][1]))
        n_bom, n_nl, n_lines = table(open(new_path, 'rb').read())
        if len(o_lines) < 3 or len(n_lines) < 2:
            continue
        lines, restored, changed = merge(o_lines, n_lines)
        if not restored and not (changed and PRIVATE.search(rel.rsplit('/', 2)[-2])):
            continue
        files[rel] = ((b'\xef\xbb\xbf' if n_bom else b'') + n_nl.join(lines).encode('utf-8') + n_nl.encode())
        episode = os.path.splitext(os.path.basename(rel))[0]
        tr = 'Settings/all_language/' + rel[len('Settings/'):]
        tr_new = os.path.join(a.settings, 'all_language', *rel[len('Settings/'):].split('/'))
        if tr in old and os.path.exists(tr_new):
            t_bom, t_nl, t_old = table(old[tr][0].data(old[tr][1]))
            u_bom, u_nl, t_new = table(open(tr_new, 'rb').read())
            tl, _, _ = merge(t_old, t_new)
            files[tr] = (b'\xef\xbb\xbf' if u_bom else b'') + u_nl.join(tl).encode('utf-8') + u_nl.encode()
        scenes = [k for k in old if k.startswith('Blueprints/Plot/Plots/') and
                  re.search(r'/' + re.escape(episode) + r'(\.|_)', k)]
        for k in scenes:
            files[k] = old[k][0].data(old[k][1])
        report.append((rel, restored, changed, len(scenes)))
        used.update(os.path.basename(old[k][0].path) for k in [rel, tr, *scenes] if k in old)

    pics = sorted(k for k in old if k.startswith(PICTURES))
    for k in pics:
        files[k] = old[k][0].data(old[k][1])
        used.add(os.path.basename(old[k][0].path))
    print(f'{len(pics)} loading picture files from 3.5')
    total = sum(r[1] for r in report)
    print(f'{len(report)} episodes, {total} lines restored, '
          f'{sum(r[2] for r in report)} lines back to the 3.5 wording, {sum(r[3] for r in report)} scene files')
    for rel, n, c, s in report:
        print(f'  {n:4} lines  {c:3} reworded  {s:2} scene files  {rel[len("Settings/dialogue/"):]}')
    if a.needed_paks:
        print('3.5 paks read:'); print(chr(10).join(sorted(used)))
    if a.dry_run or a.needed_paks or not files:
        return
    os.makedirs(os.path.dirname(pak), exist_ok=True)
    size = write_pak(pak, MOUNT, files)
    with open(os.path.join(os.path.dirname(pak), LIST_NAME), 'w', encoding='utf-8') as f:
        f.write(''.join('game/content/' + k.lower() + chr(10) for k in sorted(files)))
    print(f'wrote {pak} ({size} bytes, {len(files)} files)')

if __name__ == '__main__':
    main()
