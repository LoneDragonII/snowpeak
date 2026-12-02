"""Account profiles: which game account the next login plays, chosen in the launcher window.

Every save in data/accounts/<pid>.json is a profile (your own account saved with Save-My-Account.bat, or one made
here). data/profile.json = {"selected": <pid>, "pending": {"<pid>": "<name>"}}:
  selected  the account every login uses, whatever the login screen sends (guest, e-mail or a cached token), so
            switching accounts never needs files moved around;
  pending   new profiles not played yet: the game server creates the save at their first login (new-player flow).
No profile.json (or a selected save that no longer exists) = the old behaviour: the login decides (gameserver.py).
"""
import glob, json, os, time
from . import names

DATA = os.environ.get('SNOWPEAK_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))
PATH = os.path.join(DATA, 'profile.json')
ACCOUNTS = os.path.join(DATA, 'accounts')
FIRST_PID = 800000001        # own range: local logins use 900000001+, official accounts are far lower

def _load():
    try:
        return json.load(open(PATH, encoding='utf-8'))
    except (OSError, ValueError):
        return {}

def _save(d):
    os.makedirs(DATA, exist_ok=True)
    tmp = PATH + '.tmp'
    json.dump(d, open(tmp, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    os.replace(tmp, PATH)

def _saves():
    """{pid: path} of the saves in data/accounts (backups *.bak-* are not saves)."""
    out = {}
    for f in glob.glob(os.path.join(ACCOUNTS, '*.json')):
        stem = os.path.splitext(os.path.basename(f))[0]
        if stem.isdigit():
            out[int(stem)] = f
    return out

def profiles():
    """[{pid, name, level, kind, last}] newest-played first; kind = 'own' (saved from the official game), 'local'
    (made offline) or 'new' (not played yet)."""
    out = []
    for pid, f in _saves().items():
        try:
            p = json.load(open(f, encoding='utf-8'))['login']['Data']
        except (OSError, ValueError, KeyError):
            continue
        ch = names.get('channel') + '__'
        own = str(p.get('Account', '')).startswith(ch) and not str(p.get('Account', '')).startswith(ch + 'p') \
            and pid < FIRST_PID
        out.append({'pid': pid, 'name': p.get('Name') or f'Account {pid}', 'level': p.get('Level', 1),
                    'kind': 'own' if own else 'local', 'last': os.path.getmtime(f)})
    for pid, name in _load().get('pending', {}).items():
        if int(pid) not in _saves():
            out.append({'pid': int(pid), 'name': name, 'level': 1, 'kind': 'new', 'last': time.time()})
    return sorted(out, key=lambda r: -r['last'])

def selected():
    """The chosen pid, or None (no choice, or the chosen save is gone)."""
    pid = _load().get('selected')
    if pid is None:
        return None
    pid = int(pid)
    return pid if pid in _saves() or str(pid) in _load().get('pending', {}) else None

def select(pid):
    d = _load()
    d['selected'] = int(pid) if pid else None
    _save(d)

def new(name):
    """Reserve a new profile (its save is created at its first login) and select it. Returns the pid."""
    d = _load()
    used = set(_saves()) | {int(p) for p in d.get('pending', {})}
    pid = max([FIRST_PID - 1] + [p for p in used if p >= FIRST_PID]) + 1
    name = (name or '').strip()[:20] or f'Adjutant{pid % 10000:04d}'
    d.setdefault('pending', {})[str(pid)] = name
    d['selected'] = pid
    _save(d)
    return pid

def take_pending(pid):
    """At the first login of a new profile: its name (and forget it as pending), or None if it is not pending."""
    d = _load()
    name = d.get('pending', {}).pop(str(pid), None)
    if name is not None:
        _save(d)
    return name

def path(pid):
    return os.path.join(ACCOUNTS, f'{int(pid)}.json')
