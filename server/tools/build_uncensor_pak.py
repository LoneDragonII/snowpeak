"""Build the Snowpeak uncensor pak: everything 3.6 censored in the game files themselves, back from YOUR OWN 3.5 copy.

The game's censorship switch (config.py uncensor, sent at login) only turns off the swaps the client makes at run
time. 3.6 also edited the files: repainted outfit textures and pictures, reshaped body meshes, changed interaction
scenes and dorm rooms, and pointed the picture and gallery tables at censored variants. 3.5 still has the originals,
cooked by the same engine. This pak takes from 3.5, for every asset whose files differ between 3.5 and 3.6 and whose
set of files is the same in both:
  - outfits: textures (an asset with a .ubulk) of the operatives, their mechs and their props (Characters/Girl,
    Characters/Titan, Props/Girl; enemies are left as they are), except the censored alternates the game's own switch
    uses (folders mat_a, names with _a_ or ending in _a), and every operative's body mesh (<name>_body<NN>_skm);
  - pictures: plain textures and Spine art (atlas and skeleton) under UI, Spine, Plot/CgPlot and Startup/UI; material
    instances, sprites, widgets and blueprints there stay as 3.6 has them, and so do the icon sheets (UI/.../Textures/,
    which 3.6 packed again with its new icons), the interface itself (UI/UI) and every picture whose size 3.6
    changed (the screens are laid out for the 3.6 size: the older picture would show stretched);
  - interaction scenes: the stand-by configs (InteractionShow/*/Config), the scenarios (InteractionShowV3/*/*/Scenario)
    and the operatives' interaction blueprints (InteractionShowV3/.../CBP_Interaction_girl*);
  - dorm: the operatives' bedrooms (Maps/House/SubLevels/GirlBedRoom_*), the dorm character template and the
    operatives' own furniture (Blueprints/House/Furniture/girl*);
  - tables: resource.txt rows 3.6 pointed at another picture get the 3.5 picture back (when that picture is in the
    game or in this pak and has the shape of the 3.6 one), and the gallery's CG rows (Riki.txt type 10) get back the 3.5 picture, animated scene and
    use as loading/lobby picture. Rows 3.6 added stay.
Files are compared by size and the SHA-1 each pak stores with an entry, and unpacked only when those differ. Nothing
is downloaded and nothing from the game ships with Snowpeak. The story lines 3.6 cut come back with
tools/build_restore_pak.py.

usage: python tools/build_uncensor_pak.py --v35 <3.5 game folder> --game <run copy> [--auto] [--dry-run] [--remove]
       [--needed-paks] [--only outfits,pictures,scenes,dorm,tables]
  --auto (the launcher, every start): builds the pak when it is missing, older than this builder or made before more
  3.5 pak files were added, removes it when config.json uncensor is off.
  writes <game>/Game/Content/Paks/mods/Patch_Snowpeak_Uncensor-WindowsNoEditor_97_P.pak (delete it, or --remove, to undo)
"""
import argparse, glob, os, re, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', '..', 'research', 'tools'))
from pakwriter import write_pak

PAK_NAME = 'Patch_Snowpeak_Uncensor-WindowsNoEditor_97_P.pak'
VERSION_FILE = 'Snowpeak_Uncensor_version.txt'
OLD_FILES = ('Patch_Snowpeak_Outfits-WindowsNoEditor_97_P.pak', 'Snowpeak_Outfits_version.txt')
VERSION = '3'
MOUNT = '../../../Game/Content/'
OUTFITS = ('Characters/Girl/', 'Characters/Titan/', 'Props/Girl/')
PICTURES = ('UI/', 'Spine/', 'Plot/CgPlot/', 'Startup/UI/')
SCENES = ('Blueprints/Character/InteractionShow',)
DORM = ('Maps/House/SubLevels/', 'Blueprints/House/')
RESOURCE, RIKI = 'Settings/resource/resource.txt', 'Settings/riki/Riki.txt'
PREFIXES = OUTFITS + PICTURES + SCENES + DORM + (RESOURCE, RIKI)
CATEGORIES = ('outfits', 'pictures', 'scenes', 'dorm', 'tables')
ALTERNATE = re.compile(r'(?i)(/mat_a/|_a_|_a$)')
BODY_MESH = re.compile(r'(?i)_body\d*_skm$')
SCENE = re.compile(r'(?i)^Blueprints/Character/(InteractionShow/[^/]+/Config/|InteractionShowV3/.+/Scenario/|'
                   r'InteractionShowV3/.+/CBP_Interaction_girl[^/]*$)')
ROOM = re.compile(r'(?i)^(Maps/House/SubLevels/GirlBedRoom_\d+$|Blueprints/House/Character/HouseCharacterTemplate$|'
                  r'Blueprints/House/Furniture/girl[^/]*/)')
CLASSES = re.compile(rb'(Texture2D|SpineAtlasAsset|SpineSkeletonDataAsset|MaterialInstanceConstant|PaperSprite|'
                     rb'BlueprintGeneratedClass|WidgetBlueprintGeneratedClass)\x00')
ATLAS = '/Textures/'
CG_TYPE, CG_COLUMNS = '10', ('Extension2', 'Extension3', 'Extension6')

def index(game):
    """{'Characters/...': (pak, key)} of a game folder's paks (patches _N_P win, in order; mods not read)."""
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
                if rel.startswith(PREFIXES):
                    out[rel] = (p, k)
    return out

def sha1(hit):
    p, k = hit
    e = p.decode(p.entries[k])
    p.f.seek(e['offset'] + 28)
    return e['usize'], p.f.read(20)

def differs(h35, h36):
    """Same size and stored hash: same file. Otherwise the unpacked bytes decide (the stored hash covers the packed
    data, so a file packed again with the same content has another hash)."""
    a, b = sha1(h35), sha1(h36)
    if a == b:
        return False
    if a[0] != b[0]:
        return True
    return h35[0].data(h35[1]) != h36[0].data(h36[1])

def stems(idx):
    out = {}
    for rel in idx:
        stem, _, ext = rel.rpartition('.')
        if stem and '/' in stem:
            out.setdefault(stem, set()).add(ext.lower())
    return out

def size(idx, stem):
    """(width, height) of a cooked texture (SizeX, SizeY before the pixel format name), or None."""
    hit = idx.get(f'{stem}.uexp')
    if not hit:
        return None
    data = hit[0].data(hit[1])
    m = re.search(rb'PF_[A-Z0-9_]+\x00', data)
    if not m or m.start() < 16:
        return None
    w, h = struct.unpack_from('<ii', data, m.start() - 16)
    return (w, h) if w > 0 and h > 0 else None

def same_shape(a, b):
    return not a or not b or abs(a[0] * b[1] - a[1] * b[0]) <= 0.01 * a[0] * b[1]

def picture(hit):
    """A plain texture or Spine art: its classes are Texture2D only, or it holds a Spine atlas/skeleton."""
    found = {c.decode() for c in CLASSES.findall(hit[0].data(hit[1]))}
    return found == {'Texture2D'} or bool(found & {'SpineAtlasAsset', 'SpineSkeletonDataAsset'})

def category(stem, exts, h36):
    name = stem.rsplit('/', 1)[-1]
    if stem.startswith(OUTFITS):
        if 'ubulk' in exts and not ALTERNATE.search(stem):
            return 'outfits', None
        if BODY_MESH.search(name) and 'uexp' in exts and stem.startswith('Characters/Girl/'):
            return 'outfits', ('uexp',)
        return None, None
    if stem.startswith(PICTURES):
        if stem.startswith('UI/') and (ATLAS in stem or stem.startswith('UI/UI/')):
            return None, None
        return ('pictures', None) if 'uasset' in exts else (None, None)
    if stem.startswith(SCENES):
        return ('scenes', None) if SCENE.search(stem) else (None, None)
    if stem.startswith(DORM):
        return ('dorm', None) if ROOM.search(stem) else (None, None)
    return None, None

def pick(i35, i36, only):
    s35, s36 = stems(i35), stems(i36)
    chosen = {c: [] for c in CATEGORIES}
    for stem, exts in sorted(s36.items()):
        if s35.get(stem) != exts:
            continue
        cat, compare = category(stem, exts, i36)
        if cat not in only:
            continue
        if not any(differs(i35[f'{stem}.{e}'], i36[f'{stem}.{e}']) for e in (compare or sorted(exts))):
            continue
        if cat == 'pictures' and (not picture(i36[f'{stem}.uasset']) or size(i35, stem) != size(i36, stem)):
            continue
        chosen[cat].append(stem)
    return chosen

def table(raw):
    text = raw.decode('utf-8-sig', errors='replace')
    nl = '\r\n' if '\r\n' in text else '\n'
    lines = text.split(nl)
    while lines and lines[-1] == '':
        lines.pop()
    return raw.startswith(b'\xef\xbb\xbf'), nl, lines

def pack(bom, nl, lines):
    return (b'\xef\xbb\xbf' if bom else b'') + nl.join(lines).encode('utf-8') + nl.encode()

def asset(path):
    """Content-relative stem of a table's object path ('Pose/x.x' is under UI, '/Game/Plot/x.x' absolute)."""
    obj = path.strip().split('.')[0]
    if not obj:
        return ''
    if '/Game/' in obj:
        return obj.split('/Game/', 1)[1]
    return 'UI/' + obj

def tables(i35, i36, have, shape):
    """Merged resource.txt and Riki.txt: {rel: bytes}, and the counts of rows changed back."""
    out, counts = {}, {}
    if RESOURCE in i35 and RESOURCE in i36:
        _, _, old = table(i35[RESOURCE][0].data(i35[RESOURCE][1]))
        bom, nl, new = table(i36[RESOURCE][0].data(i36[RESOURCE][1]))
        if len(old) > 2 and len(new) > 2 and old[1] == new[1]:
            o = {ln.split('\t')[0]: ln for ln in old[2:] if ln.strip()}
            n, rows = 0, new[:2]
            for ln in new[2:]:
                key = ln.split('\t')[0]
                was = o.get(key)
                cur = ln.split('\t')[1] if len(ln.split('\t')) > 1 else ''
                if was and was != ln and len(was.split('\t')) > 1 and have(asset(was.split('\t')[1])) and \
                        shape(asset(was.split('\t')[1]), asset(cur)):
                    ln, n = was, n + 1
                rows.append(ln)
            if n:
                out[RESOURCE], counts['resource rows'] = pack(bom, nl, rows), n
    if RIKI in i35 and RIKI in i36:
        _, _, old = table(i35[RIKI][0].data(i35[RIKI][1]))
        bom, nl, new = table(i36[RIKI][0].data(i36[RIKI][1]))
        if len(old) > 2 and len(new) > 2:
            ho, hn = old[1].split('\t'), new[1].split('\t')
            if all(c in ho and c in hn for c in ('Type', 'Id') + CG_COLUMNS):
                o = {}
                for ln in old[2:]:
                    r = dict(zip(ho, ln.split('\t')))
                    o.setdefault((r.get('Type'), r.get('Id')), r)
                n, rows = 0, new[:2]
                for ln in new[2:]:
                    width = len(ln.split('\t'))
                    cells = ln.split('\t') + [''] * (len(hn) - width)
                    r = dict(zip(hn, cells))
                    was = o.get((r.get('Type'), r.get('Id')))
                    if r.get('Type') == CG_TYPE and was and any(was.get(c, '') != r.get(c, '') for c in CG_COLUMNS):
                        scene = was.get('Extension3', '')
                        if not scene or have(asset(scene)):
                            for c in CG_COLUMNS:
                                cells[hn.index(c)] = was.get(c, '')
                            keep = max([width] + [hn.index(c) + 1 for c in CG_COLUMNS if cells[hn.index(c)]])
                            ln, n = '\t'.join(cells[:keep]), n + 1
                    rows.append(ln)
                if n:
                    out[RIKI], counts['gallery rows'] = pack(bom, nl, rows), n
    return out, counts

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--v35', required=True, help='your 3.5 game folder (contains Game\\Content\\Paks)')
    ap.add_argument('--game', required=True, help='run copy (work\\v36_run)')
    ap.add_argument('--auto', action='store_true', help='build only when missing or outdated; remove when config uncensor is off')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--remove', action='store_true')
    ap.add_argument('--needed-paks', action='store_true', help='list the 3.5 pak files the restore reads (for a partial download)')
    ap.add_argument('--only', default=','.join(CATEGORIES), help='comma-separated categories: ' + ', '.join(CATEGORIES))
    a = ap.parse_args()
    only = {c.strip() for c in a.only.split(',') if c.strip()}
    mods = os.path.join(a.game, 'Game', 'Content', 'Paks', 'mods')
    pak = os.path.join(mods, PAK_NAME)
    vfile = os.path.join(mods, VERSION_FILE)
    for f in OLD_FILES:
        if os.path.exists(os.path.join(mods, f)) and not a.dry_run and not a.needed_paks:
            os.remove(os.path.join(mods, f))
    stamp = f"{VERSION} {len(glob.glob(os.path.join(a.v35, 'Game', 'Content', 'Paks', '*.pak')))} {','.join(sorted(only))}"
    if a.auto:
        sys.path.insert(0, os.path.join(HERE, '..'))
        from snowpeak import config
        if not config.get('uncensor'):
            a.remove = True
        elif os.path.exists(pak) and os.path.exists(vfile) and open(vfile, encoding='utf-8').read().strip() == stamp:
            print('uncensor pak up to date')
            return
    if a.remove:
        for f in (pak, vfile):
            if os.path.exists(f):
                os.remove(f)
        print('removed the uncensor pak')
        return
    if 'work' not in os.path.abspath(a.game).lower().replace('\\', '/').split('/') and not a.dry_run and not a.needed_paks:
        sys.exit('refusing: install the uncensor pak only into a run copy under a "work" folder, never the original game')
    i35, i36 = index(a.v35), index(a.game)
    if not i35:
        sys.exit(f'no 3.5 files found in {a.v35}')
    chosen = pick(i35, i36, only)
    s35 = stems(i35)
    files = {f'{s}.{e}': i35[f'{s}.{e}'] for c in CATEGORIES for s in chosen[c] for e in sorted(s35[s])}
    added = {f.rpartition('.')[0] for f in files}
    have = lambda stem: bool(stem) and (f'{stem}.uasset' in i36 or stem in added)
    pics = {**i36, **{f: i35[f] for f in files}}
    shape = lambda old, new: same_shape(size(pics, old), size(i36, new))
    extra, counts = tables(i35, i36, have, shape) if 'tables' in only else ({}, {})
    if a.needed_paks:
        used = {os.path.basename(p.f.name) for p, _ in files.values()}
        used |= {os.path.basename(i35[t][0].f.name) for t in extra}
        for name in sorted(used):
            print(f'Game/Content/Paks/{name}')
        return
    meshes = sum(1 for s in chosen['outfits'] if BODY_MESH.search(s.rsplit('/', 1)[-1]))
    summary = [f"{len(chosen['outfits']) - meshes} outfit textures", f'{meshes} body meshes',
               f"{len(chosen['pictures'])} pictures", f"{len(chosen['scenes'])} scene assets",
               f"{len(chosen['dorm'])} dorm assets"] + [f'{v} {k}' for k, v in counts.items()]
    if not files and not extra:
        sys.exit('nothing to restore: the 3.5 copy has none of the edited files (docs/v35_restore_filelist.txt lists them)')
    if a.dry_run:
        print(f'DRY RUN: {", ".join(summary)} ({len(files) + len(extra)} files) would be restored from 3.5')
        for c in CATEGORIES:
            for s in chosen[c]:
                print(f'  {c:8} {s}')
        for t in extra:
            print(f'  tables   {t}')
        return
    os.makedirs(mods, exist_ok=True)
    data = {rel: p.data(k) for rel, (p, k) in files.items()}
    data.update(extra)
    nbytes = write_pak(pak, MOUNT, data)
    open(vfile, 'w', encoding='utf-8').write(stamp + '\n')
    print(f'wrote {pak} ({nbytes} bytes): {", ".join(summary)} from 3.5')

if __name__ == '__main__':
    main()
