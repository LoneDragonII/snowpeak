"""Build the Snowpeak AR pak (EXPERIMENTAL): the outfits' AR mode on PC, without a camera.

Why: the AR mode (Script/AR/ArLogic.lua, screen UMG/Role/umg_role_see_vertical_ar.lua) is refused on PC by a phone
check (ArLogic.IsSupport: "ui.AR.PcTip"; the fashion screen and the lobby AR button test IsEditor or IsMobile()).
The screen itself, the AR animations and the AR light scene are in the PC files, and the developers' own PC path
(IsEditor) reports the AR camera as ready at once and places the character in front of it (CreateDebugPreview ->
OnBtnClick); a click plays the next AR animation. This pak carries those scripts with the phone checks opened for PC
and that PC path switched on. Without a camera the character stands in front of the AR screen's empty background.

The scripts come from your own extracted Script folder and are stored encrypted with the game's Lua key, like the
official ones. config.json ar_on_pc: false (or --remove) takes the pak out.

usage: python tools/build_ar_pak.py --scripts <extracted Script dir> --game <run copy> [--auto] [--remove] [--dry-run]
  writes <game>/Game/Content/Paks/mods/Patch_Snowpeak_Ar-Universal_99_P.pak
"""
import argparse, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', '..', 'research', 'tools'))
from pakwriter import write_pak

PAK_NAME = 'Patch_Snowpeak_Ar-Universal_99_P.pak'
MOUNT = '../../../Game/Content/'
PATCHES = {
    'AR/ArLogic.lua': [
        (['    if not IsMobile() then',
          '        return false, "ui.AR.PcTip"'],
         ['    if not IsMobile() then',
          '        return true, "ui.TextARCheckOK"']),
        (['        if not IsMobile() and not UE4.UGMLibrary.IsShipping() then '],
         ['        if not IsMobile() then ']),
    ],
    'UMG/Fashion/umg_fashion.lua': [
        (['    if IsEditor or IsMobile() then',
          '        if self.pRCard and not self.pRCard:IsTrial() then'],
         ['    if true then',
          '        if self.pRCard and not self.pRCard:IsTrial() then']),
    ],
    'UMG/Main/umg_main.lua': [
        (['                    if IsEditor or IsMobile() then',
          '                        if pCard and not pCard:IsTrial() then'],
         ['                    if true then',
          '                        if pCard and not pCard:IsTrial() then']),
    ],
    'UMG/Role/umg_role_see_vertical_ar.lua': [
        (['    if not IsEditor then return end',
          '    self.BtnClick.Slot:SetZOrder(3)'],
         ['    if not IsEditor and IsMobile() then return end',
          '    self.BtnClick.Slot:SetZOrder(3)']),
    ],
}

def patched(scripts):
    from sbpak import ecb, LUA_KEY
    files = {}
    for rel, subs in PATCHES.items():
        text = open(os.path.join(scripts, *rel.split('/')), 'rb').read().decode('utf-8')
        crlf = chr(13) + chr(10)
        nl = crlf if crlf in text else chr(10)
        for old, new in subs:
            old, new = nl.join(old) + nl, nl.join(new) + nl
            if text.count(old) != 1:
                sys.exit(f'{rel}: the expected code was not found (different game version?)')
            text = text.replace(old, new)
        plain = text.encode('utf-8')
        n = len(plain) - len(plain) % 16
        files[f'Script/{rel}'] = ecb(LUA_KEY, plain[:n], enc=True) + plain[n:]
    return files

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scripts', required=True, help='your extracted Script folder')
    ap.add_argument('--game', required=True, help='run copy (work\\v36_run)')
    ap.add_argument('--auto', action='store_true', help='rebuild only when missing or older than this builder')
    ap.add_argument('--remove', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    if 'work' not in os.path.abspath(a.game).lower().replace('\\', '/').split('/'):
        sys.exit('refusing: install only into a run copy under a "work" folder, never the original game')
    pak = os.path.join(a.game, 'Game', 'Content', 'Paks', 'mods', PAK_NAME)
    if a.auto:
        sys.path.insert(0, os.path.join(HERE, '..'))
        from snowpeak import config
        a.remove = a.remove or not config.get('ar_on_pc')
    if a.remove:
        if os.path.exists(pak):
            os.remove(pak)
        print('AR pak removed'); return
    if a.auto and os.path.exists(pak) and os.path.getmtime(pak) >= os.path.getmtime(__file__):
        print('AR pak: up to date'); return
    files = patched(a.scripts)
    print(f'AR on PC: {len(files)} scripts patched')
    if a.dry_run:
        return
    os.makedirs(os.path.dirname(pak), exist_ok=True)
    write_pak(pak, MOUNT, files)
    from sbpak import Pak
    p = Pak(pak)
    for k, v in files.items():
        assert p.data(k) == v, f'read-back mismatch: {k}'
    print(f'wrote {pak} (verified)')

if __name__ == '__main__':
    main()
