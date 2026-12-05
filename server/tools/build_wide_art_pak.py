"""Build the Snowpeak wide-art pak: the mall's older bundle pictures widened to the mall's picture shape.

Why: the mall's bundle page shows each bundle's ItemPicture (table purchase/ibgoods_oversea) in a 2400x1080 frame.
Newer bundles use 2400x1080 sale pictures; the older bundle pictures (UI/Pose/Sales/*truss*_1080, 1600x1080) are
stretched sideways to fill it. This pak replaces every 1600x1080 sale picture with a 2400x1080 one: the original in
the middle, transparent on both sides (the pictures are cut-outs with transparency already). They are DXT5 with one
mip, so the work is done on the compressed 4x4 blocks (an all-zero block is fully transparent): nothing is decoded
and the original pixels stay exactly as they were.

Sources: the game's own paks, then the uncensor pak when it is installed (so an uncensored picture stays
uncensored). The stamp file mods/Snowpeak_Wide_version.txt records what the pak was built from; --auto rebuilds only
when that changed.

usage: python tools/build_wide_art_pak.py --game <run copy> [--auto] [--remove] [--dry-run]
  writes <game>/Game/Content/Paks/mods/Patch_Snowpeak_Wide-WindowsNoEditor_98_P.pak
"""
import argparse, glob, os, re, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', '..', 'research', 'tools'))
from pakwriter import write_pak

VERSION = '1'
PAK_NAME = 'Patch_Snowpeak_Wide-WindowsNoEditor_98_P.pak'
STAMP = 'Snowpeak_Wide_version.txt'
UNCENSOR = 'Patch_Snowpeak_Uncensor-WindowsNoEditor_97_P.pak'
MOUNT = '../../../Game/Content/'
PREFIXES = ('UI/Pose/Sales/', 'UI/Iterative/Pose/Sales/')
NARROW, WIDE = (1600, 1080), (2400, 1080)
BLOCK = 16
CLEAR = bytes(BLOCK)

def index(game):
    from sbpak import Pak
    def order(p):
        m = re.search(r'_(\d+)_P\.pak$', p)
        return (1, int(m.group(1))) if m else (0, 0)
    paks = sorted(glob.glob(os.path.join(game, 'Game', 'Content', 'Paks', '*.pak')), key=order)
    unc = os.path.join(game, 'Game', 'Content', 'Paks', 'mods', UNCENSOR)
    if os.path.exists(unc):
        paks.append(unc)
    out = {}
    for f in paks:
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

def pad_blocks(data, w, h, nw):
    per, side = w // 4, (nw - w) // 8
    out = bytearray()
    for r in range(h // 4):
        row = data[r * per * BLOCK:(r + 1) * per * BLOCK]
        out += CLEAR * side + row + CLEAR * side
    return bytes(out)

def widen(uasset, uexp):
    """(uasset, uexp) of the same texture at WIDE size, or None when it is not a one-mip DXT5 NARROW picture."""
    m = re.search(rb'PF_DXT5\x00', uexp)
    if not m or struct.unpack_from('<ii', uexp, m.start() - 16) != NARROW:
        return None
    p = m.end()
    if struct.unpack_from('<I', uexp, p + 8)[0] != 1:
        return None
    count, disk = struct.unpack_from('<II', uexp, p + 16)
    start = p + 32
    w, h = NARROW
    if count != disk or count != w * h:
        return None
    data = pad_blocks(uexp[start:start + count], w, h, WIDE[0])
    old_wh, new_wh = struct.pack('<ii', *NARROW), struct.pack('<ii', *WIDE)
    head = bytearray(uexp[:start])
    tail = bytearray(uexp[start + count:])
    if not tail.startswith(old_wh):
        return None
    tail[:8] = new_wh
    head = bytearray(bytes(head).replace(old_wh, new_wh))
    struct.pack_into('<II', head, p + 16, len(data), len(data))
    skip = m.start() - 24
    struct.pack_into('<q', head, skip, struct.unpack_from('<q', head, skip)[0] + len(data) - count)
    new_uexp = bytes(head) + data + bytes(tail)
    asset = bytearray(uasset)
    for old, new in ((len(uexp) - 4, len(new_uexp) - 4), (len(uasset) + len(uexp) - 4, len(uasset) + len(new_uexp) - 4)):
        at = [i.start() for i in re.finditer(re.escape(struct.pack('<q', old)), bytes(asset))]
        if len(at) != 1:
            return None
        struct.pack_into('<q', asset, at[0], new)
    return bytes(asset), new_uexp

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--game', required=True, help='run copy (work\\v36_run)')
    ap.add_argument('--auto', action='store_true', help='rebuild only when the stamp changed')
    ap.add_argument('--remove', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    if 'work' not in os.path.abspath(a.game).lower().replace('\\', '/').split('/'):
        sys.exit('refusing: install only into a run copy under a "work" folder, never the original game')
    mods = os.path.join(a.game, 'Game', 'Content', 'Paks', 'mods')
    pak, stamp_file = os.path.join(mods, PAK_NAME), os.path.join(mods, STAMP)
    if a.remove:
        for f in (pak, stamp_file):
            if os.path.exists(f):
                os.remove(f)
        print('wide art pak removed'); return
    unc = os.path.join(mods, UNCENSOR)
    stamp = f'{VERSION} {os.path.getsize(unc) if os.path.exists(unc) else 0}'
    if a.auto and os.path.exists(pak) and os.path.exists(stamp_file) and open(stamp_file).read().strip() == stamp:
        print('wide art pak: up to date'); return
    idx = index(a.game)
    files = {}
    for rel in sorted(idx):
        if not rel.endswith('.uexp'):
            continue
        stem = rel[:-5]
        if f'{stem}.uasset' not in idx:
            continue
        ue, ua = idx[rel], idx[f'{stem}.uasset']
        got = widen(ua[0].data(ua[1]), ue[0].data(ue[1]))
        if got:
            files[f'{stem}.uasset'], files[rel] = got
    print(f'pictures widened from {NARROW[0]}x{NARROW[1]} to {WIDE[0]}x{WIDE[1]}: {len(files) // 2}')
    if a.dry_run or not files:
        return
    os.makedirs(mods, exist_ok=True)
    size = write_pak(pak, MOUNT, files)
    open(stamp_file, 'w').write(stamp + '\n')
    print(f'wrote {pak} ({size // 1048576} MB)')

if __name__ == '__main__':
    main()
