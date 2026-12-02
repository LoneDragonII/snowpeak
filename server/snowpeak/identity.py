"""Local login accounts (replaces the official login account service offline).

Store: data/sdk_accounts.json = {"next_uid": n, "accounts": {"<uid>": {"uid", "token", "kind", "key", "nickname", "pid"}}}
  kind/key: "guest" + deviceId, or "mail" + email address. pid = game account (data/accounts/<pid>.json), set on
  first game login. Shared by sdk_addon.py (mitmproxy process) and gameserver.py, so every access re-reads the file.
Tokens look like "sp-<uid>-<random>" so they can never be confused with real official tokens.
"""
import json, os, secrets, time

DATA = os.environ.get('SNOWPEAK_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))
PATH = os.path.join(DATA, 'sdk_accounts.json')
FIRST_UID = 900000001

def _load():
    if os.path.exists(PATH):
        return json.load(open(PATH, encoding='utf-8'))
    return {'next_uid': FIRST_UID, 'accounts': {}}

def _save(d):
    os.makedirs(DATA, exist_ok=True)
    tmp = PATH + '.tmp'
    json.dump(d, open(tmp, 'w', encoding='utf-8'), indent=1)
    os.replace(tmp, PATH)

def login(kind, key, nickname=''):
    """Find or create the local account for (kind, key); returns it with a fresh token."""
    d = _load()
    acc = next((a for a in d['accounts'].values() if a['kind'] == kind and a['key'] == key), None)
    first = acc is None
    if first:
        uid = d['next_uid']; d['next_uid'] += 1
        acc = {'uid': uid, 'kind': kind, 'key': key, 'nickname': nickname or f'Adjutant{uid % 10000:04d}',
               'pid': None, 'created': int(time.time())}
        d['accounts'][str(uid)] = acc
    acc['token'] = f'sp-{acc["uid"]}-{secrets.token_hex(8)}'
    _save(d)
    return acc, first

def by_token(token):
    if not token or not str(token).startswith('sp-'):
        return None
    return next((a for a in _load()['accounts'].values() if a.get('token') == token), None)

def by_uid(uid):
    return _load()['accounts'].get(str(uid))

def set_pid(uid, pid):
    d = _load()
    if str(uid) in d['accounts']:
        d['accounts'][str(uid)]['pid'] = pid
        _save(d)

def claimed_pids():
    """Game account ids already linked to a local login."""
    return {str(a.get('pid')) for a in _load()['accounts'].values() if a.get('pid')}

def login_payload(acc, first=False):
    """data object of the SDK's login and loginByToken calls (same shape as the official reply)."""
    uid = acc['uid']
    return {'uid': uid, 'type': acc['kind'], 'status': 0, 'token': acc['token'], 'passportId': str(uid),
            'ksOpenId': f'sp_{uid}', 'email': acc['key'] if acc['kind'] == 'mail' else '',
            'nickname': acc['nickname'],
            'associatedAccounts': [{'thirdPartyType': t, 'bindStatus': t == acc['kind'], 'nickname': ''}
                                   for t in ('mail', 'google', 'twitter', 'guest', 'steam')],
            'playerFillAgeUrl': '', 'thirdPartyUid': str(uid), 'isFirstLogin': first, 'isNeedKoreaSciAuth': False}
