"""Web responder without any recordings (as on other people's installs): every call the game makes at start gets
Snowpeak's own reply, and a guest login works. No network: the add-on is called directly.
usage: python tests/test_sdk_builtin.py   (no -I: needs mitmproxy installed)
"""
import json, os, sys, tempfile
os.environ['SNOWPEAK_DATA'] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import sdk_addon
from snowpeak import names
SDK, CH = names.get('sdk'), names.get('channel')
from mitmproxy.test import tflow, tutils

sdk_addon.MIRROR = tempfile.mkdtemp()
o = sdk_addon.Offline()
fails = 0
def check(c, m):
    global fails
    print(('PASS ' if c else 'FAIL ') + m); fails += 0 if c else 1
def call(host, path, method='GET', body=b''):
    f = tflow.tflow(req=tutils.treq(host='127.0.0.1', port=443, path=path, method=method.encode(), content=body))
    f.request.headers['Host'] = host
    o.request(f)
    return f.response.status_code, f.response.text

check(not o.table, 'no recordings loaded')
s, b = call(SDK, f'/{CH}/config')
d = json.loads(b)['data']
check(s == 200 and 'guest' in d['loginType'] and len(d['accountPublicKey']) > 100, 'SDK config: guest/mail login, a public key')
for path in ('/getGameConfig', f'/{CH}/authentication/check', f'/{CH}/getIpArea', '/data/report/v3'):
    s, b = call(SDK, path)
    check(s == 200 and json.loads(b).get('code') in (0, '0'), f'{path} answered')
s, b = call('content.cdn.example', '/webfile/europe/announce/config/pc-pc.json')
check(s == 200 and json.loads(b) == {'announce': []}, 'no notices')
s, _ = call('dl.cdn.example', '/PC/updates/version_require.json')
check(s == 404, 'patch check: nothing to download')
s, b = call(names.get('serverlist_eu'), '/query')
check(s == 200 and json.loads(b)[0]['host'] == '127.0.0.1', 'server list points at the local game server')
s, b = call(SDK, f'/{CH}/login', 'POST', json.dumps({'thirdPartyType': 'guest', 'deviceId': 't'}).encode())
check(s == 200 and json.loads(b)['data'].get('token', '').startswith('sp-'), 'guest login gets a local account')
print('ALL PASS' if not fails else f'{fails} FAILED')
sys.exit(1 if fails else 0)
