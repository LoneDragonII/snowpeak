"""Login routing test in a throwaway data folder: imported account via a real (captured) token, and a brand-new
account via a local guest login.
usage: python -I tests/test_login.py <captured login blob .bin> <captured messages.jsonl with the client's ReqLogin>
"""
import base64, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(HERE, '..')
data = tempfile.mkdtemp()
os.environ['SNOWPEAK_DATA'] = data
sys.path.insert(0, SERVER)
from snowpeak import identity, names, pb
# safety: never run against the real server data
assert os.path.abspath(identity.DATA) == os.path.abspath(data), f'identity.DATA not redirected: {identity.DATA}'

blob, msgs = sys.argv[1], sys.argv[2]
real_login = next(json.loads(l) for l in open(msgs, encoding='utf-8') if json.loads(l)['dir'] == 'C' and json.loads(l)['op'] == 1)
port = 15299
proc = subprocess.Popen([sys.executable, os.path.join(SERVER, 'gameserver.py'), '--port', str(port), '--import', blob],
                        env=dict(os.environ), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
time.sleep(2.5)
if proc.poll() is not None:
    sys.exit('server failed to start')
fails = 0

def check(cond, msg):
    global fails
    print(('PASS ' if cond else 'FAIL ') + msg); fails += 0 if cond else 1

def login(hdr_hex, body, op=None, schema=None):
    s = socket.create_connection(('127.0.0.1', port), timeout=5)
    h = bytes.fromhex(hdr_hex)
    if op is not None:
        h = h[:2] + struct.pack('<H', op) + h[4:]
    s.sendall(h[:10] + struct.pack('<I', len(body)) + h[14:39] + body)
    s.settimeout(1.5); buf = b''
    try:
        while True:
            d = s.recv(65536)
            if not d: break
            buf += d
    except socket.timeout:
        pass
    s.close()
    ln = struct.unpack_from('<I', buf, 10)[0]
    b = buf[39:39 + ln]
    return pb.decode(zlib.decompress(b) if b[:2] == b'\x78\x9c' else b, schema or pb.RSP_LOGIN)

try:
    r = login(real_login['hdr'], bytes.fromhex(real_login['body_hex']))
    check(r['Data']['Pid'] and len(r['Data']['Items']) > 100, f'real token -> imported account (pid {r["Data"]["Pid"]}, {len(r["Data"]["Items"])} items)')

    unread = [it['Id'] for it in r['Data']['Items'] if not int(it.get('Flag') or 0) & 4][:3]
    if unread:
        h = bytes.fromhex(real_login['hdr'])
        body = bytes.fromhex(real_login['body_hex'])
        s = socket.create_connection(('127.0.0.1', port), timeout=5)
        s.sendall(h[:10] + struct.pack('<I', len(body)) + h[14:39] + body)
        time.sleep(1.5)
        ids = pb.encode({'Ids': unread}, {1: ('Ids', 'pu', None)})
        s.sendall(h[:2] + struct.pack('<H', 1015) + h[4:10] + struct.pack('<I', len(ids)) + h[14:39] + ids)
        time.sleep(1.0); s.close(); time.sleep(0.5)
        saved_items = {it['Id']: it for it in json.load(open(os.path.join(data, 'accounts', f'{r["Data"]["Pid"]}.json'), encoding='utf-8'))['login']['Data']['Items']}
        check(all(int(saved_items[i].get('Flag') or 0) & 4 for i in unread), f'items marked seen by the client stay seen (read flag saved for {len(unread)} items)')
    acc, first = identity.login('guest', 'test-device-1')
    tok = base64.b64encode(json.dumps({'authToken': acc['token'], 'uid': str(acc['uid'])}).encode()).decode()
    body = pb.encode({'Provider': names.get('provider'), 'Token': tok}, {1: ('Provider', 's', None), 2: ('Token', 's', None)})
    r2 = login(real_login['hdr'], body)
    check(first and r2['Data']['Pid'] == acc['uid'] and r2['Data']['Level'] == 1 and not r2['Data'].get('Items'),
          f'guest login -> new account (pid {r2["Data"]["Pid"]}, level {r2["Data"]["Level"]})')
    acc2, first2 = identity.login('guest', 'test-device-1')
    tok2 = base64.b64encode(json.dumps({'authToken': acc2['token'], 'uid': str(acc2['uid'])}).encode()).decode()
    r3 = login(real_login['hdr'], pb.encode({'Provider': names.get('provider'), 'Token': tok2}, {1: ('Provider', 's', None), 2: ('Token', 's', None)}))
    check(not first2 and r3['Data']['Pid'] == acc['uid'], 'same device logs back into the same account')
    check(os.path.exists(os.path.join(data, 'accounts', f'{acc["uid"]}.json')), 'new account saved to its own file')
    f = os.path.join(data, 'accounts', f'{acc["uid"]}.json')
    saved = json.load(open(f, encoding='utf-8'))
    saved['login']['Data']['GachaRecords'] = {'1000': [{'nTime': 1, 'nId': 1000, 'nOrder': 1, 'tbGDPL': [1, 1, 1, 1]}]}
    json.dump(saved, open(f, 'w', encoding='utf-8'))
    acc3, _ = identity.login('guest', 'test-device-1')
    tok3 = base64.b64encode(json.dumps({'authToken': acc3['token'], 'uid': str(acc3['uid'])}).encode()).decode()
    r4 = login(real_login['hdr'], pb.encode({'Provider': names.get('provider'), 'Token': tok3}, {1: ('Provider', 's', None), 2: ('Token', 's', None)}))
    check(r4['Data']['Pid'] == acc['uid'] and 'GachaRecords' in json.load(open(f, encoding='utf-8'))['login']['Data'],
          'a save with a pull history logs in (history kept in the save)')
    saved = json.load(open(f, encoding='utf-8'))
    saved['login']['Data'].update(Vigor=0, LastVigorTime=int(time.time()) - 350)
    json.dump(saved, open(f, 'w', encoding='utf-8'))
    acc4, _ = identity.login('guest', 'test-device-1')
    tok4 = base64.b64encode(json.dumps({'authToken': acc4['token'], 'uid': str(acc4['uid'])}).encode()).decode()
    body4 = pb.encode({'Provider': names.get('provider'), 'Token': tok4}, {1: ('Provider', 's', None), 2: ('Token', 's', None)})
    h = bytes.fromhex(real_login['hdr'])
    s = socket.create_connection(('127.0.0.1', port), timeout=5)
    s.sendall(h[:10] + struct.pack('<I', len(body4)) + h[14:39] + body4)
    s.settimeout(1.0); buf, t0, ticks = b'', time.time(), []
    while time.time() - t0 < 40 and not ticks:
        try:
            d = s.recv(65536)
            if not d: break
            buf += d
        except socket.timeout:
            pass
        while len(buf) >= 39 and len(buf) >= 39 + struct.unpack_from('<I', buf, 10)[0]:
            ln, op = struct.unpack_from('<I', buf, 10)[0], struct.unpack_from('<H', buf, 2)[0]
            m, buf = buf[39:39 + ln], buf[39 + ln:]
            if op == 1004:
                ticks.append(pb.decode(zlib.decompress(m) if m[:1] == bytes([0x78]) else m, pb.NTF_SYNC_PLAYER).get('Core') or {})
    s.close()
    core = ticks[0] if ticks else {}
    check(str(core.get('2', core.get(2))) == '1' and int(core.get('4', core.get(4)) or 0) > 0, f'stamina regenerates while connected: sync pushed within 40 s ({core})')
    rc = login(real_login['hdr'], pb.encode({'Pid': acc['uid'], 'SessionId': 'x'}, pb.REQ_RECONNECT), 3, pb.RSP_RECONNECT)
    check(rc.get('Data', {}).get('Pid') == acc['uid'] and rc.get('SessionId'), 'reconnect returns the current save of that player')
finally:
    proc.terminate()
    out = proc.communicate(timeout=5)[0]
    print('--- server log ---\n' + out)
    shutil.rmtree(data, ignore_errors=True)
print('FAILED' if fails else 'ALL PASSED', fails)
sys.exit(1 if fails else 0)
