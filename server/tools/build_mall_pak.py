"""Build the Snowpeak mall mod pak from YOUR OWN extracted 3.6 tables: every non-default outfit permanently on sale
for Premium (premium currency, earned by playing).

Why: the mall (Script/Purchase/IBShop.lua) only lists items inside their StartTime-EndTime from the client table
purchase/ibgoods_oversea.txt. Every outfit's sale window ended long ago, and some outfits were never sold there.
This pak overrides that one table: existing outfit rows get permanent dates (original price kept), and outfits that
never had a mall row get one (price by rarity, default 128). Outfit bundles (boxes 4/8: an outfit with its add-ons)
stay listed too, and so do the Recommended page's outfit and bundle panels (purchase/ibshoptab_oversea.txt rows of
WidgetType 1 whose tbParam {2, goods...} names only such goods; the client hides a panel once its goods are owned).
It also overrides item/templates/card_skin.txt: the character wardrobe hides every outfit whose IsShow is 1 unless it
is owned (client Item/Fashion.lua: bIsShow = IsShow ~= 1), which was how the official game hid outfits that were off
sale. IsShow is cleared for every outfit, and GetType/GetWay point at the outfit's mall row so the wardrobe shows a
Buy button. Nothing else changes.

usage: python tools/build_mall_pak.py --settings <extracted Settings dir> --game <run copy, e.g. work/v36_run>
  writes <game>/Game/Content/Paks/mods/Patch_Snowpeak_Mall-Universal_90_P.pak (loads after the official patches
  _1.._11_P and before mods named _100_P), and server/data/overrides/purchase/ibgoods_oversea.json plus
  item/templates/card_skin.json so the server sees the same tables. Remove the mod by deleting that one .pak file
  (and those overrides files).
Never run it against the original game folder: only the run copy.
"""
import argparse, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pakwriter import write_pak
from convert_tables import convert

PAK_NAME = 'Patch_Snowpeak_Mall-Universal_90_P.pak'
FOREVER = ('[202001010000]', '[209912312359]')
PRICE_BY_COLOR = {5: 128, 4: 68}
DEFAULT_PRICE = 48
TABLE = 'purchase/ibgoods_oversea.txt'
TAB_TABLE, RECOMMEND = 'purchase/ibshoptab_oversea.txt', 1
# outfits (7) and the add-ons sold for them: weapon skins (17), interactive 3D scenes (19), outfit parts (20),
# phone-call companions (25). Their mall rows get permanent dates; the add-on pages only show an add-on once the
# matching outfit is owned (client IBLogic.Check*Show).
COSMETIC_GENRES = {7, 17, 19, 20, 25}
BUNDLE = (4, 8)

def lua_list(v):
    return '{' + ','.join(str(x) for x in v) + '}'

def parse_lua_ints(s):
    s = s.strip().strip('{}')
    return [int(x) for x in s.split(',') if x.strip().lstrip('-').isdigit()] if s else []

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--settings', required=True)
    ap.add_argument('--game', required=True)
    ap.add_argument('--overrides', default=os.path.join(HERE, '..', 'data', 'overrides'))
    ap.add_argument('--dry-run', action='store_true', help='build and verify in a temp folder, install nothing')
    a = ap.parse_args()

    src = os.path.join(a.settings, *TABLE.split('/'))
    raw = open(src, 'rb').read()
    bom = raw.startswith(b'\xef\xbb\xbf')
    text = raw.decode('utf-8-sig')
    nl = '\r\n' if '\r\n' in text else '\n'
    lines = text.split(nl)
    cols = lines[1].split('\t')
    ci = {c: i for i, c in enumerate(cols)}

    def cell(row, c):
        return row[ci[c]] if ci[c] < len(row) else ''

    def setc(row, c, v):
        while len(row) <= ci[c]:
            row.append('')
        row[ci[c]] = v

    rows = [l.split('\t') for l in lines[2:]]
    listed, changed, max_gid, permanent = set(), 0, 0, set()
    for r in rows:
        if len(r) <= ci['Item'] or not cell(r, 'GoodsId').strip().isdigit():
            continue
        max_gid = max(max_gid, int(cell(r, 'GoodsId')))
        item = parse_lua_ints(cell(r, 'Item'))
        if item and (item[0] in COSMETIC_GENRES or tuple(item[:2]) == BUNDLE):
            if item[0] == 7:
                listed.add(tuple(item[:4]))
            for c, v in (('StartTime', FOREVER[0]), ('EndTime', FOREVER[1]), ('ShowStartTime', FOREVER[0]), ('ShowEndTime', FOREVER[1])):
                setc(r, c, v)
            changed += 1
            permanent.add(int(cell(r, 'GoodsId')))

    # the outfit table, from the same Settings folder
    sk_lines = open(os.path.join(a.settings, 'item', 'templates', 'card_skin.txt'), encoding='utf-8-sig').read().splitlines()
    sk_cols = sk_lines[1].split('\t'); si = {c: i for i, c in enumerate(sk_cols)}
    added = []
    gid = max(max_gid + 1, 9001)
    while rows and rows[-1] == ['']:
        rows.pop()
    for l in sk_lines[2:]:
        v = l.split('\t')
        if len(v) < 4 or not v[0].strip().isdigit():
            continue
        g = tuple(int(x) for x in v[:4])
        if g[3] == 1 or g in listed:            # default outfits are already owned; mall rows already handled
            continue
        color = int(v[si['Color']]) if 'Color' in si and si['Color'] < len(v) and v[si['Color']].strip().isdigit() else 0
        price = PRICE_BY_COLOR.get(color, DEFAULT_PRICE)
        r = [''] * len(cols)
        for c, val in (('Id', '4'), ('GoodsId', str(gid)), ('Type', '5'), ('Item', lua_list([*g, 1])),
                       ('LimitType', '4'), ('LimitTimes', '1'), ('Cost2', lua_list([1, price])),
                       ('StartTime', FOREVER[0]), ('EndTime', FOREVER[1]), ('ShowStartTime', FOREVER[0]),
                       ('ShowEndTime', FOREVER[1]), ('Index', '1')):
            r[ci[c]] = val
        rows.append(r); added.append((g, gid, price)); gid += 1
    out_text = nl.join(lines[:2] + ['\t'.join(r) for r in rows]) + nl
    data = (b'\xef\xbb\xbf' if bom else b'') + out_text.encode('utf-8')

    # card_skin.txt: show every outfit in the wardrobe, with a Buy button that opens its mall row
    goods_of = {}
    for r in rows:
        if len(r) > ci['Item'] and cell(r, 'GoodsId').strip().isdigit() and cell(r, 'Id').strip() == '4':
            it = parse_lua_ints(cell(r, 'Item'))
            if it and it[0] == 7:
                goods_of.setdefault(tuple(it[:4]), int(cell(r, 'GoodsId')))
    sk_raw = open(os.path.join(a.settings, 'item', 'templates', 'card_skin.txt'), 'rb').read()
    sk_bom = sk_raw.startswith(b'\xef\xbb\xbf')
    sk_text = sk_raw.decode('utf-8-sig')
    sk_nl = '\r\n' if '\r\n' in sk_text else '\n'
    sk_all = sk_text.split(sk_nl)
    shown = 0
    for n in range(2, len(sk_all)):
        v = sk_all[n].split('\t')
        if len(v) < 4 or not v[0].strip().isdigit():
            continue
        g = tuple(int(x) for x in v[:4])
        while len(v) < len(sk_cols):
            v.append('')
        if v[si['IsShow']].strip() == '1':
            v[si['IsShow']] = ''; shown += 1
        if g in goods_of:
            v[si['GetType']] = '2'; v[si['GetWay']] = str(goods_of[g])
        sk_all[n] = '\t'.join(v)
    sk_data = (b'\xef\xbb\xbf' if sk_bom else b'') + sk_nl.join(sk_all).encode('utf-8')

    tab_raw = open(os.path.join(a.settings, *TAB_TABLE.split('/')), 'rb').read()
    tab_text = tab_raw.decode('utf-8-sig')
    tab_nl = '\r\n' if '\r\n' in tab_text else '\n'
    tab_all = tab_text.split(tab_nl)
    tc = {c: i for i, c in enumerate(tab_all[1].split('\t'))}
    panels = 0
    for n in range(2, len(tab_all)):
        v = tab_all[n].split('\t')
        if len(v) <= max(tc['tbParam'], tc['EndTime']) or v[tc['WidgetType']].strip() != str(RECOMMEND):
            continue
        param = parse_lua_ints(v[tc['tbParam']])
        if len(param) >= 2 and param[0] == 2 and all(g in permanent for g in param[1:]):
            v[tc['StartTime']], v[tc['EndTime']] = FOREVER
            tab_all[n] = '\t'.join(v); panels += 1
    tab_data = (b'\xef\xbb\xbf' if tab_raw.startswith(b'\xef\xbb\xbf') else b'') + tab_nl.join(tab_all).encode('utf-8')

    import tempfile
    pak_dir = os.path.join(tempfile.mkdtemp(), 'mods') if a.dry_run else os.path.join(a.game, 'Game', 'Content', 'Paks', 'mods')
    if not a.dry_run:
        exe = os.path.join(a.game, 'Game', 'Binaries', 'Win64', 'Game.exe')
        if not os.path.exists(exe):
            sys.exit(f'not a game folder: {a.game}')
        if 'work' not in os.path.abspath(a.game).lower().replace('\\', '/').split('/'):
            sys.exit('refusing: install the mall pak only into a run copy under a "work" folder, never the original game')
    os.makedirs(pak_dir, exist_ok=True)
    pak = os.path.join(pak_dir, PAK_NAME)
    if os.path.exists(pak) and os.path.islink(pak):
        sys.exit('refusing to overwrite a link')
    files = {'purchase/ibgoods_oversea.txt': data, 'item/templates/card_skin.txt': sk_data, TAB_TABLE: tab_data}
    size = write_pak(pak, '../../../Game/Content/Settings/', files)

    # verify by reading it back with the project's pak reader
    sys.path.insert(0, os.path.join(HERE, '..', '..', 'research', 'tools'))
    try:
        from sbpak import Pak
        p = Pak(pak)
        for k, v in files.items():
            assert p.data(k) == v, f'read-back mismatch: {k}'
        verified = f'verified: {len(p.entries)} entries, mount {p.mount}'
    except ImportError:
        verified = 'not verified (research/tools/sbpak.py not available)'

    ov = os.path.join(a.overrides if not a.dry_run else tempfile.mkdtemp(), 'purchase')
    os.makedirs(ov, exist_ok=True)
    tmp_txt = os.path.join(ov, 'ibgoods_oversea.txt')
    open(tmp_txt, 'wb').write(data)
    convert(tmp_txt, os.path.join(ov, 'ibgoods_oversea.json'))
    os.remove(tmp_txt)
    ov_sk = os.path.join(os.path.dirname(ov), 'item', 'templates')
    os.makedirs(ov_sk, exist_ok=True)
    tmp_txt = os.path.join(ov_sk, 'card_skin.txt')
    open(tmp_txt, 'wb').write(sk_data)
    convert(tmp_txt, os.path.join(ov_sk, 'card_skin.json'))
    os.remove(tmp_txt)

    print(f'{"DRY RUN " if a.dry_run else ""}wrote {pak} ({size} bytes); {verified}')
    print(f'outfit, add-on and bundle rows made permanent: {changed}; outfits newly listed: {len(added)} '
          f'(prices: {sorted({p for _, _, p in added})}); wardrobe: {shown} outfits unhidden; recommended panels kept: {panels}; '
          f'server overrides: {ov}')
    print('remove the mod: delete that .pak file' + ('' if a.dry_run else
          ' and server/data/overrides/purchase/ibgoods_oversea.json + item/templates/card_skin.json'))

if __name__ == '__main__':
    main()
