# Snowpeak: offline server for a certain gacha game

**Snowpeak** is a free, open-source offline server for a certain gacha game (an anime third-person shooter), made
for preservation. It runs only on your own PC. The unmodified PC client of the game's final version connects to it,
so you can play fully offline: story, events, outfits, recruitment and your own saved account, with no internet
connection.

Snowpeak is made for that one game only. It is not a general tool and does not work with any other game.

Snowpeak on GitHub: [LoneDragonII/snowpeak](https://github.com/LoneDragonII/snowpeak) ·
[latest release](https://github.com/LoneDragonII/snowpeak/releases/latest)

## Scam warning

Snowpeak is free and open source. It sells nothing and asks for no money or donations. If anyone charged you for it,
that was a scam.

## Bring your own game

This repository contains only our own code, documentation and the community memes in `art\` used as splash pictures.
It has no game files, binaries, extracted assets, data tables, scripts, keys or account data, and we will not share
any. You get the game versions below yourself, from your own game library, and Snowpeak builds everything it needs from
them on your own PC: the run copy, the tables and every mod pak.

## Versions you need

All three are PC builds of the same Steam depot. Only the first is required; the other two unlock the optional extras.

| Folder in Snowpeak | Version | Built (inside the manifest) | Needed for |
|---|---|---|---|
| `games\3.6\` | 3.6 (final) | the last update | everything (required) |
| `games\3.5\` | 3.5 | 2026-02-28 | earlier dialogue, uncensored outfits, pictures and scenes |
| `games\1.4\` | 1.4 | 2023-12-19 | original voices, the oldest events |

- **3.6:** your normal installed copy is this version. Copy the whole folder into `games\3.6\` (Steam: Manage →
  Browse local files). All versions live side by side in `games\`; your account and settings stay in `server\data\`,
  so nothing else ever has to be moved.
- **3.5 and 1.4:** download them yourself from Steam with your own account, as described in "Downloading 3.5 and
  1.4" below. Whatever you add, Snowpeak builds what it needs from it the next time you start it; the launcher shows
  which versions it found and what is missing without them.

Snowpeak never changes these folders; it only reads them.

### Downloading 3.5 and 1.4

**Why the exact numbers are not written here:** this project never names the game it works with, in its code or in
its documentation. That keeps it a general offline-server project rather than a download guide for one specific
game, and keeps it from being found by searching for that game. The download command needs three numbers that
identify the game, so you look them up once yourself (about two minutes). They are public: no account or special
access is needed to see them.

**What you need:** [DepotDownloader](https://github.com/SteamRE/DepotDownloader) (free, open source) and the Steam
account that owns the game. Steam only gives old versions to accounts that own the game, so you log in with your own.
Snowpeak never sees your login: DepotDownloader talks to Steam directly.

**Step 1: find the three numbers on [SteamDB](https://steamdb.info/)** (search for the game's name there):

1. **App ID** (`<app>`): the number at the top of the game's page, also in its address (`steamdb.info/app/<app>/`).
   You can also see it in Steam: your game's folder `steamapps` has a file `appmanifest_<app>.acf`.
2. **Depot ID** (`<depot>`): open the **Depots** tab and take the game's main Windows content depot (the large one,
   tens of GB, not a language or soundtrack depot).
3. **Manifest ID** (`<manifest>`): click that depot and open its **Manifests** tab. SteamDB lists the date each
   version went live, which can be a few days after the build date in the table above:
   - **1.4:** the **oldest** manifest in the list (SteamDB shows 2023-12-25; it was built 2023-12-19).
   - **3.5:** the first manifest SteamDB lists **on or just after 2026-02-28**.

   Each version has its own manifest; the app and depot numbers are the same for both.
4. **Check it before the big download:** add `-manifest-only` to the command in step 2 and run it. DepotDownloader
   then only writes a small text file (`manifest_<depot>_<manifest>.txt`) whose third line reads
   `Manifest ID / date : <manifest> / <date>`. The date must be **12/19/2023** for 1.4 and **02/28/2026** for 3.5. If
   it is, run the same command again without `-manifest-only`.

**Step 2: download** into Snowpeak's `games` folder (run from the Snowpeak folder; replace `<you>` with your Steam
account name; DepotDownloader asks for your password and Steam Guard code):

Only the files Snowpeak reads (recommended: about 9 GB for 3.5, 0.7 GB for 1.4), with the file lists in `docs\`:

    DepotDownloader -username <you> -app <app> -depot <depot> -manifest <manifest-3.5> -filelist docs/v35_restore_filelist.txt -dir games/3.5
    DepotDownloader -username <you> -app <app> -depot <depot> -manifest <manifest-1.4> -filelist docs/v14_voice_filelist.txt -dir games/1.4

Or a whole build (needed for the oldest events, which use the full 1.4 build, not only the voice files):

    DepotDownloader -username <you> -app <app> -depot <depot> -manifest <manifest-1.4> -dir games/1.4

**Step 3:** start Snowpeak as usual. Do the downloads soon: old versions may not stay downloadable forever.

### Uncensored: 3.5 is required

The final version censored many files by overwriting them: outfit textures and body shapes, character pictures and
animated art, interaction scenes and dorm rooms. The originals are no longer in 3.6, so **the full uncensor needs your
own 3.5 files in `games\3.5\`** (the 9 GB file list above is enough). Without them you only get what the game's own
switch can restore (the files 3.6 still ships in both versions).

1. Download 3.5 as in "Downloading 3.5 and 1.4" above (the `docs/v35_restore_filelist.txt` command), into
   `games\3.5\`. Do it soon: old versions may not stay downloadable forever.
2. Start Snowpeak as usual. The uncensor file is built once, at the next start (about a minute).

Snowpeak does not include, link to or support other uncensor mods: they ship the game's own files, and we never
distribute game files. If you have one installed, remove it, as it overrides Snowpeak's version.

## Overview

- `server/gameserver.py`: game server (TCP, port 5200), the protocol codec and the RPC handlers
- `server/sdk_addon.py`: answers the client's HTTPS calls locally (server list, login, notices)
- `server/tools/`: first-run setup, table converter, builders for the optional mod paks, the launcher window
- `server/tests/`: tests (always run on temporary copies of the data)
- `research/tools/`: archive reader and setup helpers

All traffic stays on `127.0.0.1`.

## Requirements

- Windows 10 or 11
- [Python 3.11+](https://www.python.org/downloads/) (tick "Add python.exe to PATH")
- Your own installed copy of the game (final PC version)

## Running

1. Clone or download this repository.
2. Copy your own game folder into `games\3.6\`, so that `games\3.6\Game\Binaries\Win64\Game.exe` exists.
3. Double-click `Snowpeak.bat`.

The first run sets everything up from your own files (a few minutes the first time): it installs two Python packages
(`cryptography`, `mitmproxy`), reads what it needs from your own `Game.exe`, makes a linked run copy in `work\` (no extra
disk space; your game folder is never changed), extracts the tables and builds the mod files. After that, each start
shows a small launcher window, asks Windows once for administrator rights (for a temporary hosts-file entry, removed
when you close the game) and starts the game. Log in as guest or with a local account: nothing is sent anywhere.

`server/Play-Offline.bat` starts the same thing with a console window (for testing); `Stop-Offline.bat` cleans up if something was left
running. `python server/tools/setup_game.py [--game <folder>] [--force]` runs the setup steps one by one.

## Safety

- Snowpeak never connects to any official service. The run copy in `work\` carries a small mod that points every
  server-list address at a name that cannot exist on the internet.
- Windows Firewall rules block the run copy's `Game.exe` from the internet (your normal install is not affected). To
  remove them, as administrator: `Get-NetFirewallRule -DisplayName 'Snowpeak*' | Remove-NetFirewallRule`.
- Snowpeak refuses to start while another copy of the game is running.
- No DLL injection and no patched binaries: the client runs unmodified, and every change is a separate mod pak built
  on your PC from your own files.

## Feature list

* [x] Login, local accounts, several saves side by side
* [x] Lobby, profile page, lobby character and outfits
* [x] Story, daily and event stages with rewards and stamina
* [x] Characters, weapons and support gear: levels, breakthroughs and upgrades
* [x] Inventory, item boxes, synthesis and recycling
* [x] Shops and the in-game mall (every outfit obtainable with currency earned by playing)
* [x] Wardrobe and outfit scenes
* [x] Pick-your-own recruitment banners
* [x] Past events selectable at launch
* [x] Quests with daily and weekly resets
* [x] Archive and collection entries
* [x] Dorm
* [x] Event minigames and modes (built, being tested)
* [x] Weekly boss challenge and challenge tower keep rotating, with bosses picked at random each week (built, being tested)
* [x] Returning-player event, new-player limited character (built, being tested)
* [x] Dialogue and voice lines from earlier versions, optional, from your own older copies (built, being tested)
* [ ] Mail (reading works; new mails are not sent yet)
* [ ] LAN co-op

Community testing and pull requests are welcome: please include the server log of the run
(`server\logs\<time>\gameserver.log`) when you report a problem, and run `python server/tests/run_all.py <your account
file>` before opening a pull request.

## Optional extras

All of these are built on your PC from the versions you downloaded yourself; nothing is shipped.

- **Earlier dialogue:** with `games\3.5\` in place (see "Versions you need"), lines that were changed in the final
  version are put back from it at the next start.
- **Uncensored:** the final version edited many files themselves: outfit textures and body shapes, character
  pictures and animated art, interaction scenes, dorm rooms, and the picture and gallery tables. With `games\3.5\`
  in place, all of these are put back from 3.5 at the next start (once, about a minute). It follows `uncensor` in
  `server/config.json`: set it to `false` and the file is removed again.
- **Earlier voices:** with `games\1.4\` in place, pick **Voices** in the launcher window (new, original or mixed).
- **The oldest events (experimental):** with the full 1.4 build in `games\1.4\`, events 1-4 are rebuilt from it once,
  at the next start (a few minutes), and can then be picked in the launcher.
- **Your own save:** `Save-My-Account.bat` keeps a copy of your own account data, with your consent, while the
  official service is still running. It explains what it does and asks before anything happens. Use at your own risk.

Each extra adds its own `Patch_Snowpeak_*` file in
`work\v36_run\Game\Content\Paks\mods`; delete that file to undo it.

## Being looked into

- **AR mode on PC:** outfits with an AR set only open their AR mode on phones. We are looking into showing it on PC
  (without a camera).
- **Phones (Android):** only the PC version can be played offline for now. Android may come later; iPhone is not
  realistic (it does not allow a changed app or redirected connections).
- **More from 3.5:** more of the content the final version changed or removed, restored from your own 3.5 copy.

Known issue: one recruitment voice line was reported in another language than the one set in the game. If you hear
this, please report which character and which language.

## Settings (`server/config.json`, optional)

| Key | Default | Meaning |
|---|---|---|
| `money_daily_login` | 60 | mall currency on the first login of each day |
| `money_first_clear` | 30 | extra mall currency for a stage's first clear |
| `money_per_clear` | 5 | mall currency per stage clear |
| `gold_daily_login` | 480 | recruitment currency on the first login of each day |
| `gold_first_clear` | 160 | extra recruitment currency for a stage's first clear |
| `gold_per_clear` | 80 | recruitment currency per stage clear |
| `uncensor` | true | turns off the game's own censorship switches; with 3.5 in place also restores the earlier dialogue and the files the final version censored |
| `update_check` | auto | `auto` installs new Snowpeak releases at start, `ask` asks first, `never` turns updates off |
| `dev_grants_enabled` | false | allows `server/tools/dev_grant.py` (testing only) |

## Updates

Snowpeak updates itself: at every start it looks at this repository's latest release and, when there
is a newer one, installs it and shows what changed, so there is no need to download or clone it again. Only
Snowpeak's own files are replaced (a git clone is updated with `git pull`); your games, saves, settings and everything
built from your game files are left alone, and if an update can't finish, every file is put back as it was. Nothing
about you or your game is sent. Set `update_check` in `server/config.json` to `ask` or `never` to change this.

## Credits

See `CREDITS.md`.

## License

This repository is licensed under the [MIT License](LICENSE).

## Notes on use

This software is intended for research, preservation and testing in a local environment. It is not intended for
unauthorized access to, interference with, or commercial use of any official service.

## Legal disclaimer

Snowpeak was developed for educational, research and preservation purposes and is not affiliated with or endorsed by
the game's developer or publisher.

- All trademarks, copyrights and other intellectual property related to the original game belong to their respective
  owners.
- This repository does not include any copyrighted game assets, binaries or master data.
- Use this software at your own risk. The authors assume no responsibility for any damages or legal consequences
  resulting from its use.

If you are a rights holder and have concerns about this software, please open an issue and we will respond promptly,
including changing or removing anything you ask.
