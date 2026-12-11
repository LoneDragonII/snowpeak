"""Build the Snowpeak gacha mod pak from YOUR OWN extracted 3.6 tables: permanent "choose what to pull for" banners,
one for characters (every 5-star character) and one for weapons (every signature weapon), shown together as the first
tab of the echo screen ("Oriented Echo", with the game's own character/weapon switch).

How: the game already has "pick-up" banners (gacha/gacha.txt Type 6): the player picks one entry of the banner's
PickUp list [[sub-banner id, item], ...] (client Gacha.Req_PickUp, UI PickUp4) and then pulls on that item's own
limited banner. Two official families exist; --mode picks one:
  sp (default) the [SP] kind: the featured item is guaranteed (characters by pull 100, weapons by pull 80), no 50/50;
  st           the [ST] kind (characters only): a 5-star by pull 80, 50/50, guaranteed featured after a loss.
Rates, pity and the ten-pull 4-star guarantee come from the official tables. The echo screen only shows banners listed
in gacha/gacha_group (client umg_gacha CheckInit); rows with the same name share one tab, so ours go first, together.
Items that had a limited banner (Type 2, 4 or 5) use it (its own art, rates and pity). Characters that never had one get a sub-banner
copied from an official one, with a one-character featured pool gacha/pool/snowpeak_up_<D>_<P>.txt, and the
character's own gacha spine art (shown without the banner video: PoolVideo 1).
Pulls cost the official tickets; tickets are bought with Gold (item/exchange), Gold with Premium (1:1).
The client locks a pick-up choice once made (Script/UMG/Gacha/umg_gacha.lua BtnChoose) and warns twice before
choosing (umg_gacha_choosetip4.lua). The pak carries those two scripts with one change each: for Snowpeak's banners
(id >= 1000) the choice can be changed at any time and the lock warnings are skipped. The scripts are taken from your
own extracted Script folder and stored encrypted with the game's Lua key, like the official ones.

usage: python tools/build_gacha_pak.py --settings <extracted Settings dir> --game <run copy, e.g. work/v36_run>
                                       [--mode sp|st] [--dry-run]
  writes <game>/Game/Content/Paks/mods/Patch_Snowpeak_Gacha-Universal_91_P.pak and server/data/overrides/gacha/...
  so the server sees the same tables. Remove it by deleting that .pak and server/data/overrides/gacha.
"""
import argparse, os, re, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pakwriter import write_pak
from convert_tables import convert

PAK_NAME = 'Patch_Snowpeak_Gacha-Universal_91_P.pak'
FOREVER = '{202001010000,209912312359}'
GROUP_NAME = 'gacha.10001_detailtitle4'          # "Oriented Echo": the tab name (an existing game text)
# per banner: id, first new sub-banner id, the official Type 6 pick-up banner and Type 2 limited banner to copy,
# item genre, top rarity of the family, featured-pool layout to copy for new sub-banners (None: only official ones)
BANNERS = {
    'sp': [dict(kind='character', id=1000, first_sub=1001, pick='197', sub='163', genre=1, top=6, pool_tpl='pool015', weight=100),
           dict(kind='weapon', id=1100, first_sub=1101, pick='198', sub='164', genre=2, top=6, pool_tpl=None, weight=100)],
    'st': [dict(kind='character', id=1000, first_sub=1001, pick='97', sub='63', genre=1, top=5, pool_tpl='pool51', weight=500)],
}
VARIANT = {1: '', 2: 'a', 3: 'b', 4: 'c'}         # character version -> spine folder suffix (Girl008a = character 8, 2nd version)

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

def ints(s):
    return [int(x) for x in re.findall(r'-?\d+', s or '')]

def lua_gdpl(g):
    return '{' + ','.join(map(str, g)) + '}'

def lua_items(s):
    """Split the top level of a Lua table literal '{a,{b,c},'d'}' into its item strings."""
    s = s.strip()[1:-1]
    out, depth, cur, q = [], 0, '', None
    for ch in s:
        if q:
            cur += ch
            if ch == q:
                q = None
            continue
        if ch in '\'"':
            q = ch
        elif ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
        if ch == ',' and depth == 0:
            out.append(cur); cur = ''
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--settings', required=True)
    ap.add_argument('--game', required=True)
    ap.add_argument('--overrides', default=os.path.join(HERE, '..', 'data', 'overrides'))
    ap.add_argument('--mode', choices=sorted(BANNERS), default='sp')
    ap.add_argument('--scripts', help='extracted Script folder (default: next to --settings)')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    S = a.settings

    bom, nl, lines = read_table(os.path.join(S, 'gacha', 'gacha.txt'))
    cols = lines[1].split('\t'); ci = {c: i for i, c in enumerate(cols)}
    rows = {l.split('\t')[0]: l.split('\t') for l in lines[2:] if l.split('\t')[0].strip().isdigit()}
    cell = lambda r, c: r[ci[c]] if ci[c] < len(r) else ''
    pools_of = lambda r: re.findall(r"'([^']+)'", cell(r, 'Pool'))

    def pool_rows(name):
        p = os.path.join(S, 'gacha', 'pool', f'{name}.txt')
        if not os.path.exists(p):
            return []
        _, _, pl = read_table(p)
        pc = pl[1].split('\t'); pi = {c: i for i, c in enumerate(pc)}
        out = []
        for l in pl[2:]:
            v = l.split('\t')
            if v and v[0].strip().isdigit():
                out.append({'rarity': int(v[pi['Rarity']] or 0), 'gdpl': tuple(ints(v[pi['GDPL']])),
                            'up': (v[pi['UPTag']] if pi['UPTag'] < len(v) else '').strip() == '1'})
        return out

    _, _, cl = read_table(os.path.join(S, 'item', 'templates', 'card.txt'))
    cc = cl[1].split('\t'); cci = {c: i for i, c in enumerate(cc)}
    five_star = [tuple(int(x) for x in v[:4]) for v in (l.split('\t') for l in cl[2:])
                 if len(v) > cci['Color'] and v[0].strip().isdigit() and v[cci['Color']].strip() == '5']

    added_rows, new_pools, picks_rows, reports = [], {}, [], []
    for B in BANNERS[a.mode]:
        tpl = rows[B['sub']]
        tag = cell(tpl, 'ProtectTag')
        # the latest official limited banner of this family for every featured item
        limited = {}
        for bid, r in sorted(rows.items(), key=lambda x: int(x[0])):
            pools = pools_of(r)
            if cell(r, 'Type').strip() not in ('2', '4', '5') or cell(r, 'ProtectTag').strip() != tag or len(pools) != 2:
                continue
            for e in pool_rows(pools[1]):
                if e['up'] and e['rarity'] == B['top'] and e['gdpl'][0] == B['genre']:
                    limited[e['gdpl']] = bid
        wanted = five_star if B['genre'] == 1 else sorted(limited)
        picks, made, next_id = [], [], B['first_sub']
        for g in wanted:
            sub = limited.get(g)
            if not sub and B['pool_tpl']:
                sub = str(next_id); next_id += 1
                pname = f'snowpeak_up_{g[1]}_{g[2]}'
                r = list(tpl) + [''] * (len(cols) - len(tpl))
                r[ci['ID']] = sub
                r[ci['PoolTime']] = FOREVER
                tpl_feat = pools_of(tpl)[1]
                for c in ('Pool', 'ProtectNum', 'UpNum', 'ProtectCount'):
                    r[ci[c]] = cell(tpl, c).replace(f"'{tpl_feat}'", f"'{pname}'")
                # art: an official banner of this character if any (video, title graphic, voice); otherwise the
                # character's own gacha spine without video (PoolVideo 1 = show the spine), title graphic or voice
                art = next((cell(x, 'ShowResource') for x in rows.values()
                            if cell(x, 'ShowResource').startswith("{'uw_gacha_roleup'")
                            and lua_items(cell(x, 'ShowResource'))[8:9] == [lua_gdpl(g)]), None)
                if art:
                    r[ci['ShowResource']] = art
                else:
                    sp = f'Girl{g[1]:03d}{VARIANT.get(g[2], "")}'
                    res = lua_items(cell(tpl, 'ShowResource'))
                    res[2] = f"'/Game/Spine/Hero/{sp}/GachaGirl_{sp[4:]}.GachaGirl_{sp[4:]}'"
                    res[7] = 'nil'
                    res[8] = lua_gdpl(g)
                    res[10] = 'nil'
                    r[ci['ShowResource']] = '{' + ','.join(res) + '}'
                    r[ci['PoolVideo']] = '1'
                added_rows.append(r)
                _, pnl, plines = read_table(os.path.join(S, 'gacha', 'pool', f"{B['pool_tpl']}.txt"))
                new_pools[pname] = (False, pnl, plines[:2] + [f"1\t{B['top']}\t{lua_gdpl(g)}\t{B['weight']}\t1\t"])
                made.append(g)
            if sub:
                picks.append((sub, g))
        pick = list(rows[B['pick']]) + [''] * (len(cols) - len(rows[B['pick']]))
        pick[ci['ID']] = str(B['id'])
        pick[ci['PoolTime']] = FOREVER
        pick[ci['Index']] = '9999'
        pick[ci['PickUp']] = '{' + ','.join(f'{{{s},{lua_gdpl(g)}}}' for s, g in picks) + '}'
        picks_rows.append(pick)
        reports.append(f"{B['kind']} banner {B['id']}: {len(picks)} to choose from "
                       f"({len(picks) - len(made)} on their own limited banner, {len(made)} given a new one)")
    gacha_data = write_bytes(bom, nl, lines + ['\t'.join(r) for r in added_rows + picks_rows])

    # echo screen tabs: gacha/gacha_group in order; same name = same tab (character + weapon switch). Ours first.
    gbom, gnl, gl = read_table(os.path.join(S, 'gacha', 'gacha_group.txt'))
    gcols = gl[1].split('\t'); gi = {c: i for i, c in enumerate(gcols)}
    grows = [l.split('\t') for l in gl[2:] if l.split('\t')[0].strip().isdigit()]
    ours = []
    for n, B in enumerate(BANNERS[a.mode], 1):
        r = [''] * len(gcols)
        r[gi['poolid']], r[gi['poolname']], r[gi['gachaid']] = str(n), GROUP_NAME, str(B['id'])
        ours.append(r)
    for r in grows:
        r[gi['poolid']] = str(int(r[gi['poolid']]) + len(ours))
    group_data = write_bytes(gbom, gnl, gl[:2] + ['\t'.join(r) for r in ours + grows])

    files = {'Settings/gacha/gacha.txt': gacha_data, 'Settings/gacha/gacha_group.txt': group_data}
    for name, (pb, pnl, pl) in new_pools.items():
        files[f'Settings/gacha/pool/{name}.txt'] = write_bytes(pb, pnl, pl)

    # client scripts: let Snowpeak's pick-up banners change their choice at any time
    scripts = a.scripts or os.path.join(S, '..', 'Script')
    own = min(B['id'] for B in BANNERS[a.mode])
    # each patch: (old lines, new lines), matched line by line
    patches = {
        'UMG/Gacha/umg_gacha.lua': [(
            ['                local nPickUp = realCfg:GetCurrentPickUp() or 0',
             '                if nPickUp ~= 0 then'],
            ['                local nPickUp = realCfg:GetCurrentPickUp() or 0',
             f'                if nPickUp ~= 0 and realCfg.nId < {own} then  -- Snowpeak: own banners can always re-pick'])],
        'UMG/Gacha/umg_gacha_choosetip4.lua': [(
            ['        if true then'],
            [f'        if cfg.nId < {own} then  -- Snowpeak: no lock warnings on own banners'])],
    }
    sys.path.insert(0, os.path.join(HERE, '..', '..', 'research', 'tools'))
    from sbpak import ecb, LUA_KEY
    for rel, subs in patches.items():
        src = open(os.path.join(scripts, *rel.split('/')), 'rb').read()
        text = src.decode('utf-8')
        crlf = chr(13) + chr(10)
        nlc = crlf if crlf in text else chr(10)
        for old, new in subs:
            old, new = nlc.join(old) + nlc, nlc.join(new) + nlc
            if text.count(old) < 1:
                sys.exit(f'{rel}: the expected code was not found (different game version?)')
            text = text.replace(old, new, 1)
        plain = text.encode('utf-8')
        n = len(plain) - len(plain) % 16
        files[f'Script/{rel}'] = ecb(LUA_KEY, plain[:n], enc=True) + plain[n:]

    pak_dir = os.path.join(tempfile.mkdtemp(), 'mods') if a.dry_run else os.path.join(a.game, 'Game', 'Content', 'Paks', 'mods')
    if not a.dry_run:
        if not os.path.exists(os.path.join(a.game, 'Game', 'Binaries', 'Win64', 'Game.exe')):
            sys.exit(f'not a game folder: {a.game}')
        if 'work' not in os.path.abspath(a.game).lower().replace('\\', '/').split('/'):
            sys.exit('refusing: install the gacha pak only into a run copy under a "work" folder, never the original game')
    os.makedirs(pak_dir, exist_ok=True)
    pak = os.path.join(pak_dir, PAK_NAME)
    size = write_pak(pak, '../../../Game/Content/', files)
    sys.path.insert(0, os.path.join(HERE, '..', '..', 'research', 'tools'))
    try:
        from sbpak import Pak
        p = Pak(pak)
        for k, v in files.items():
            assert p.data(k) == v, f'read-back mismatch: {k}'
        verified = f'verified: {len(p.entries)} entries'
    except ImportError:
        verified = 'not verified (research/tools/sbpak.py not available)'

    ov = a.overrides if not a.dry_run else tempfile.mkdtemp()
    shutil.rmtree(os.path.join(ov, 'gacha'), ignore_errors=True)     # no leftovers from an earlier build
    for k, v in files.items():
        if not k.startswith('Settings/'):
            continue
        k = k[len('Settings/'):]
        dst = os.path.join(ov, *k.split('/'))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        open(dst, 'wb').write(v)
        convert(dst, dst[:-4] + '.json')
        os.remove(dst)

    print(f'{"DRY RUN " if a.dry_run else ""}wrote {pak} ({size} bytes); {verified}')
    print(f'mode {a.mode}: ' + '; '.join(reports) + f'; server overrides: {os.path.join(ov, "gacha")}')

if __name__ == '__main__':
    main()
