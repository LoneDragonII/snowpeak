"""Server settings. Defaults below; override any of them in server/config.json (same keys).

Money (premium currency, "Premium", money type 1) is how outfits are bought in the mall (48 / 68 / 128 Money each),
so it must be earnable by playing. Gold (money type 2) buys gacha tickets (160 per ticket), so it is the
gacha currency earned by playing. Defaults: an outfit every day or two and a pull every couple of stages.
  money_daily_login      Premium once per calendar day on the first login
  money_first_clear      extra Premium the first time a story/event stage is cleared
  money_per_clear        Premium for every daily, story or event stage clear (x the stage multiplier)
  money_achievement      Premium per achievement reward claimed (used once achievement handlers exist)
  gold_daily_login   Gold once per calendar day on the first login
  gold_first_clear   extra Gold the first time a story/event stage is cleared
  gold_per_clear     Gold for every daily, story or event stage clear (x the stage multiplier)
  bp_exp_daily_login     battle pass exp once per calendar day on the first login (1000 exp = 1 pass level)
  bp_exp_first_clear     extra battle pass exp the first time a story/event stage is cleared
  bp_exp_per_clear       battle pass exp for every daily, story or event stage clear (x the stage multiplier)
  quest_untracked_complete   quests whose progress the server can't count yet (minigames, co-op, upgrades...) are
                         shown as done for daily/weekly tasks, active event missions and pass missions (true/false)
  uncensor               turn off the game's own censorship switches at login (SKIN_AMEND_SWITCH and the account-date
                         shield): original pictures, scenes and voices (true/false). The cut story lines come back
                         with the restore pak (tools/build_restore_pak.py), the outfits, pictures, scenes,
                         dorm rooms and gallery tables 3.6 edited with tools/build_uncensor_pak.py (both from your own
                         3.5 copy).
  quest_untracked_per_day   of those, one-time quests (season-long pass missions, event missions) done per new day
  reply_unknown_calls    calls no handler covers yet get an empty reply instead of none, so screens don't hang (true/false)
  language               the server language sent at login in SettingControl (the official servers sent en_US)
  loading_story_cgs      story CGs in the loading-picture rotation too (tools/build_art_pak.py; off: real loading pictures only)
  loading_old_pictures   old patches' startup pictures in the loading rotation through redirects (tools/build_art_pak.py);
                         off: some loadings (the lobby after login, missions) showed them white
  boss_rotation          weekly Boss Challenge bosses: "random" (a shuffled weekly rotation of every past period's bosses,
                         forever) or "official" (the table's own dates, which end in December 2026)
  unlimited_goods        shop goods ids whose purchase limit never runs out (the count is cleared after each purchase);
                         default: the logistics shop's talent reroll item (1825), which the game only sold 5 of
  ar_on_pc               EXPERIMENTAL, off by default: the outfits' AR mode on PC without a camera (tools/build_ar_pak.py)
dev_grants_enabled: allows server/tools/dev_grant.py to add currency to an account. Testing tool, OFF by default.
"""
import json, os

DEFAULTS = {
    'money_daily_login': 60,
    'money_first_clear': 30,
    'money_per_clear': 5,
    'money_achievement': 5,
    'gold_daily_login': 480,
    'gold_first_clear': 160,
    'gold_per_clear': 80,
    'bp_exp_daily_login': 300,
    'bp_exp_first_clear': 200,
    'bp_exp_per_clear': 100,
    'quest_untracked_complete': True,
    'quest_untracked_per_day': 3,
    'uncensor': True,
    'reply_unknown_calls': True,
    'dev_grants_enabled': False,
    'language': 'en_US',
    'loading_story_cgs': False,
    'loading_old_pictures': False,
    'boss_rotation': 'random',
    'unlimited_goods': [1825],
    'ar_on_pc': False,
}
PATH = os.environ.get('SNOWPEAK_CONFIG', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'config.json'))

def get(key):
    cfg = dict(DEFAULTS)
    if os.path.exists(PATH):
        try:
            cfg.update(json.load(open(PATH, encoding='utf-8')))
        except ValueError:
            pass
    return cfg[key]
