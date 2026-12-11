"""mitmproxy addon: answer all of Game.exe's HTTP(S) calls locally (offline SDK / CDN / server list).

Run (in a normal user terminal; local mode redirects only Game.exe, no system proxy or hosts change):
  mitmdump --mode local:Game.exe --set connection_strategy=lazy -s E:\\snowpeak\\server\\sdk_addon.py

- server list (/query on *serverlist*) -> our game server (SNOWPEAK_GS_HOST/PORT, default 127.0.0.1:5200)
- every other request -> the newest captured response (200 preferred; e.g. the patch check is a captured 404) for the same host+path from research/cdn_mirror
  (login chain, game config, announcements, banners, favor mails, chat polling, telemetry acks)
- not captured (or no research/cdn_mirror at all, as on other people's installs) -> Snowpeak's own minimal replies
  (BUILTIN: SDK config with login types guest/mail and a public key generated at start, no age check, no notices or
  banners, telemetry acknowledged, patch check 404, chat empty)
- anything else -> 200 {"code":0,"msg":"ok","data":{}} and a log line
No request ever goes upstream.
"""
import hashlib, base64, csv, json, os, sys
from urllib.parse import urlsplit, parse_qs
from mitmproxy import http, ctx

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from snowpeak import identity, names  # noqa: E402
MIRROR = os.path.join(HERE, '..', 'research', 'cdn_mirror')
GS_HOST = os.environ.get('SNOWPEAK_GS_HOST', '127.0.0.1')
GS_PORT = int(os.environ.get('SNOWPEAK_GS_PORT', '5200'))
SDK = names.get('sdk')
CH = names.get('channel')
HOST_ALIASES = {'169347254fc731b0edc5c46ce903ca749984b3bc283c01046975bb9157ec4ebd': SDK, '4aa8604859719b50736878a6f5803f78c3b2067dce7e64af5ebcc0d248cac66c': names.get('sdk_data')}

def norm_host(h):
    return HOST_ALIASES.get(hashlib.sha256(str(h).encode()).hexdigest(), h)

def _public_key():
    try:
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives import serialization
        k = rsa.generate_private_key(public_exponent=65537, key_size=1024).public_key()
        return base64.b64encode(k.public_bytes(serialization.Encoding.DER,
                                               serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
    except Exception:
        return ''

def request_host(flow):
    """The name the game asked for: the Host header, else the TLS server name (in reverse mode mitmproxy 12's
    pretty_host is the reverse target, not that name)."""
    h = flow.request.host_header or getattr(flow.client_conn, 'sni', None) or flow.request.pretty_host
    return h.split(':')[0] if h and not h.startswith('[') else (h or '')

OK = {'code': 0, 'msg': 'Operation Successful'}

def builtin_replies():
    """(host, path) -> (status, body, content type): Snowpeak's own replies for the SDK and web calls the game makes."""
    j = 'application/json'
    def ok(data):
        return 200, json.dumps(dict(OK, data=data)), j
    return {
        (SDK, '/getGameConfig'): (200, json.dumps({'code': '0', 'msg': 'success', 'data': {
            'agreementUpdateTime': '0', 'qqGroup': None, 'appDownLoadUrl': '', 'openActivationCode': False,
            'loginType': ['channel'], 'enableReportDataToDouyin': False}}), j),
        (SDK, f'/{CH}/config'): ok({
            'platformPrivacyAgreement': '', 'payType': [], 'loginType': ['mail', 'guest'], 'closeGeetest': True,
            'userAgreement': '', 'privacyAgreement': '', 'initPrivacyUpdateTime': 0, 'platformUserAgreement': '',
            'accountPublicKey': _public_key(), 'payChannel': [], 'registerPrivacyUrl': '', 'loginPrivacyUrl': ''}),
        (SDK, f'/{CH}/authentication/check'): ok({'needAuthentication': False, 'age': -1, 'country': '',
                                                    'needInvokeAgeTips': False}),
        (SDK, f'/{CH}/getIpArea'): ok({'areacode': '', 'country': '', 'timeZone': 'UTC+8'}),
        (SDK, '/data/report/v3'): (200, json.dumps({'code': 0, 'message': 'success'}), j),
        (names.get('sdk_data'), '/bisdk/batchpush'): (200, 'success', 'text/plain'),
        ('*', '/announce/config'): (200, json.dumps({'announce': []}), j),
        ('*', '/banner/config'): (200, json.dumps({'banner': None}), j),
        ('*', '/jump/config'): (200, json.dumps({'jump': []}), j),
        ('*', '/mail/favorMails.json'): (200, '[]', j),
        ('*', '/updates/version_require.json'): (404, '', 'application/xml'),
        ('*', '/chat/'): (200, '', 'text/plain'),
        ('*', '/gpm_upload'): (200, json.dumps({'ret': 0}), 'text/plain'),
    }

def builtin(table, host, path):
    hit = table.get((host, path))
    if hit:
        return hit
    return next((v for (h, frag), v in table.items() if h == '*' and frag in path), None)

class Offline:
    def __init__(self):
        self.table = {}
        self.builtin = builtin_replies()
        idx = os.path.join(MIRROR, '_index.tsv')
        csv.field_size_limit(10**7)
        rows = csv.DictReader(open(idx, encoding='utf-8'), delimiter='\t') if os.path.exists(idx) else []
        for row in rows:
            if row['method'] == 'TCP' or not row['status'] or not row['saved']:
                continue
            u = urlsplit(row['url'])
            path = u.path.rstrip('/')
            if '/chat/' in path:
                path = path.rsplit('/', 1)[0]  # chat polls end in a timestamp
            key = (norm_host(u.hostname or ''), path)
            old = self.table.get(key)
            if old and old[2] == 200 and row['status'] != '200':
                continue  # keep a 200 over later errors
            self.table[key] = (os.path.join(MIRROR, row['saved']), row['content_type'], int(row['status']))
        print(f'[snowpeak] {len(self.table)} captured endpoints; game server {GS_HOST}:{GS_PORT}', flush=True)

    def request(self, flow: http.HTTPFlow):
        host = norm_host(request_host(flow))
        path = flow.request.path.split('?', 1)[0].rstrip('/')
        if 'serverlist' in host and path == '/query':
            body = json.dumps([{'platform': 'PC', 'version': '3.6.0', 'host': GS_HOST, 'port': GS_PORT}])
            flow.response = http.Response.make(200, body, {'Content-Type': 'text/plain; charset=utf-8'})
            print(f'[snowpeak] server list -> {GS_HOST}:{GS_PORT}', flush=True)
            return
        if host == SDK and self.local_login(flow, path):
            return
        lookup = path.rsplit('/', 1)[0] if '/chat/' in path else path
        hit = self.table.get((host, lookup))
        if hit:
            fpath, ctype, status = hit
            flow.response = http.Response.make(status, open(fpath, 'rb').read(), {'Content-Type': ctype or 'application/json'})
            if '/chat/' not in path and 'report' not in path and 'batchpush' not in path:
                print(f'[snowpeak] replay {flow.request.method} {host}{path}', flush=True)
            return
        own = builtin(self.builtin, host, path)
        if own:
            status, body, ctype = own
            flow.response = http.Response.make(status, body, {'Content-Type': ctype})
            if '/chat/' not in path and 'report' not in path and 'batchpush' not in path:
                print(f'[snowpeak] built-in {flow.request.method} {host}{path}', flush=True)
            return
        print(f'[snowpeak] NOT CAPTURED {flow.request.method} {host}{flow.request.path[:120]} -> default ok', flush=True)
        flow.response = http.Response.make(200, b'{"code":0,"msg":"ok","data":{}}', {'Content-Type': 'application/json'})

    # ---------- local accounts (guest / mail login without the official service) ----------
    def _json_reply(self, flow, data, code=0):
        body = json.dumps({'code': code, 'msg': 'Operation Successful' if code == 0 else 'failed', 'data': data})
        flow.response = http.Response.make(200, body, {'Content-Type': 'application/json'})

    def local_login(self, flow, path):
        try:
            body = json.loads(flow.request.get_text() or '{}')
        except ValueError:
            body = {}
        if path == f'/{CH}/login':
            kind = body.get('thirdPartyType') or ('mail' if body.get('email') else 'guest')
            key = (body.get('email') or '').strip().lower() if kind == 'mail' else body.get('deviceId') or body.get('identifier') or 'device'
            if kind not in ('guest', 'mail'):
                kind = 'guest'
            acc, first = identity.login(kind, key)
            print(f'[snowpeak] local {kind} login -> uid {acc["uid"]}{" (new)" if first else ""}', flush=True)
            self._json_reply(flow, identity.login_payload(acc, first))
            return True
        if path == f'/{CH}/loginByToken':
            acc = identity.by_token(body.get('token'))
            if acc:
                self._json_reply(flow, identity.login_payload(acc)); return True
            return False   # not a local token: replay the captured reply (imported account)
        if path == f'/{CH}/getAccountInfoForGame':
            acc = identity.by_uid(body.get('uid')) or identity.by_token(body.get('token'))
            if acc:
                self._json_reply(flow, {'bindAccountTypes': [acc['kind']], 'channelUid': str(acc['uid']),
                                        'loginAccountType': acc['kind'], 'nickName': acc['nickname'],
                                        'passportId': str(acc['uid']), 'uid': f'{CH}__{acc["uid"]}'})
                return True
            return False
        if path.startswith('/account/query-uid/'):
            q = parse_qs(urlsplit(flow.request.url).query).get('authInfo', [''])[0]
            try:
                tok = json.loads(base64.b64decode(q + '==')).get('authToken')
            except Exception:
                tok = None
            acc = identity.by_token(tok)
            if acc:
                flow.response = http.Response.make(200, json.dumps({'code': '0', 'msg': 'success',
                                                   'data': {'uid': f'{CH}__{acc["uid"]}'}}), {'Content-Type': 'application/json'})
                return True
            return False
        return False

addons = [Offline()]
