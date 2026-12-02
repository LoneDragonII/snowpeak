"""Account profiles test: the account chosen in the launcher is the one every login gets, whatever the login sends.
usage: python -I tests/test_profiles.py <account.json>   (works on a temporary copy; the real save is not touched)
"""
import base64, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, zlib
HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(HERE, '..')
data = tempfile.mkdtemp()
os.environ['SNOWPEAK_DATA'] = data
sys.path.insert(0, SERVER)
from snowpeak import pb, profiles, identity, names
src = sys.argv[1]
own = int(json.load(open(src, encoding='utf-8'))['login']['Data']['Pid'])
os.makedirs(os.path.join(data, 'accounts'))
shutil.copy(src, os.path.join(data, 'accounts', f'{own}.json'))

fails = 0
def check(c, m):
    global fails
    print(('PASS ' if c else 'FAIL ') + m); fails += 0 if c else 1

port = 15320
proc = subprocess.Popen([sys.executable, os.path.join(SERVER, 'gameserver.py'), '--port', str(port)],
                        env=dict(os.environ), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
def wait_port(p, secs=30):
    end = time.time() + secs
    while time.time() < end:
        try:
            socket.create_connection(('127.0.0.1', p), timeout=1).close(); return True
        except OSError:
            time.sleep(0.3)
    return False

def send(s, op, body):
    s.sendall(bytes([1, 0x1f]) + struct.pack('<H', op) + bytes(6) + struct.pack('<II', len(body), 0) + bytes(21) + body)

def read_all(s):
    s.settimeout(2); buf = b''
    try:
        while True:
            d = s.recv(65536)
            if not d: break
            buf += d
    except socket.timeout:
        pass
    ops, i = [], 0
    while i + 39 <= len(buf):
        ln = struct.unpack_from('<I', buf, i + 10)[0]
        ops.append(struct.unpack_from('<H', buf, i + 2)[0]); i += 39 + ln
    return ops

def login(token):
    body = pb.encode({'Provider': names.get('provider'), 'Token': base64.b64encode(json.dumps(token).encode()).decode()},
                     {1: ('Provider', 's', None), 2: ('Token', 's', None)})
    hdr = b'\x01\x1f' + struct.pack('<H', 1) + bytes(6) + struct.pack('<II', len(body), 0) + bytes(21)
    s = socket.create_connection(('127.0.0.1', port), timeout=5)
    s.sendall(hdr + body)
    s.settimeout(2); buf = b''
    try:
        while True:
            d = s.recv(65536)
            if not d: break
            buf += d
    except socket.timeout:
        pass
    s.close()
    ln = struct.unpack_from('<I', buf, 10)[0]; b = buf[39:39 + ln]
    return pb.decode(zlib.decompress(b) if b[:2] == b'\x78\x9c' else b, pb.RSP_LOGIN)['Data']

try:
    assert wait_port(port), 'server did not start'
    guest, _ = identity.login('guest', 'some-device')
    gtok = {'authToken': guest['token'], 'uid': str(guest['uid'])}
    profiles.select(own)
    r = login(gtok)
    check(r['Pid'] == own and len(r['Items']) > 100, f'chosen own account: a guest login gets it (pid {r["Pid"]})')
    new = profiles.new('Tester')
    check(profiles.selected() == new and any(p['kind'] == 'new' for p in profiles.profiles()), 'new profile reserved and chosen')
    r = login(gtok)
    check(r['Pid'] == new and r['Name'] == 'Tester' and r['Level'] == 1, f'its first login creates it: {r["Pid"]} {r["Name"]} level {r["Level"]}')
    check(os.path.exists(profiles.path(new)) and not profiles.profiles()[0]['kind'] == 'new', 'save written, no longer pending')
    # the new player's name screen: ReqRename (op 5) -> RspRename (op 6), name saved, rename counter set
    tb = pb.encode({'Provider': names.get('provider'), 'Token': base64.b64encode(json.dumps(gtok).encode()).decode()},
                   {1: ('Provider', 's', None), 2: ('Token', 's', None)})
    sk = socket.create_connection(('127.0.0.1', port), timeout=5)
    send(sk, 1, tb); read_all(sk)
    send(sk, 5, pb.encode({'Name': 'Renamed'}, {1: ('Name', 's', None)}))
    ops = read_all(sk); sk.close()
    saved = json.load(open(profiles.path(new), encoding='utf-8'))['login']['Data']
    check(6 in ops and saved['Name'] == 'Renamed', f'rename answered (ops {ops}) and saved: {saved["Name"]}')
    # values the client stores itself (op 1011 / 1012) are saved; the prologue's last settlement is answered
    sk = socket.create_connection(('127.0.0.1', port), timeout=5)
    send(sk, 1, tb); read_all(sk)
    send(sk, 1011, pb.encode({'Gid': 99, 'Sid': 7, 'Val': 4}, {1: ('Gid', 'u', None), 2: ('Sid', 'u', None), 3: ('Val', 'u', None)}))
    send(sk, 1012, pb.encode({'Gid': 98, 'Sid': 1, 'Val': 'hello'}, {1: ('Gid', 'u', None), 2: ('Sid', 'u', None), 3: ('Val', 's', None)}))
    param = json.dumps({'sCmd': 'Chapter_NewPrologueSettlement', 'tbParam': {'nID': 50174, 'bWaitServer': True}})
    send(sk, 7, pb.encode({'Api': 'Chapter_DealLevelSettlement', 'Param': param}, pb.CALL))
    ops = read_all(sk)
    send(sk, 7, pb.encode({'Api': 'GuideLogic_SetBeginner', 'Param': json.dumps({'nType': 2})}, pb.CALL))
    send(sk, 7, pb.encode({'Api': 'ReservationReward_Gain', 'Param': '{}'}, pb.CALL))
    send(sk, 7, pb.encode({'Api': 'Chapter_SyncGuideLevelPassData', 'Param': json.dumps({'tbData': [[10121, 2], [50171, 1]]})}, pb.CALL))
    ops2 = read_all(sk); sk.close()
    from snowpeak.account import Account, attr_key
    a2 = Account.load(profiles.path(new))
    check(a2.get_attr(99, 7) == 4 and a2.get_str_attr(98, 1) == 'hello', 'client-stored values saved (1011, 1012)')
    check(1010 in ops and a2.get_attr(22, 50174) == 1, f'prologue settlement answered (ops {ops}) and level 50174 cleared')
    from snowpeak import starter
    cards = [it for it in a2.p['Items'] if it['Template'] & 0xffff == 1]
    team = next((l for l in a2.p.get('Solutions', []) if l.get('Index') == 1), {})
    check(len(cards) == 2 and team.get('Member1') and team.get('Member2'), f'prologue end: starting characters {len(cards)} and team 1 {team}')
    check(1010 in ops2 and a2.get_attr(187, 1) == 2 and a2.get_attr(110, 1) == 1,
          f'beginner/veteran choice answered (ops {ops2}) and saved')
    check(a2.get_attr(22, 10121) == 2 and a2.get_attr(21, 50171) >> 8 & 1, 'prologue levels reported by the client are recorded')
    r = login({'authToken': 'anything-else', 'uid': '1'})
    check(r['Pid'] == new, 'any other login also gets the chosen profile')
    profiles.select(own)
    r = login(gtok)
    check(r['Pid'] == own, 'switching back to the own account')
    check({p['pid'] for p in profiles.profiles()} == {own, new}, 'both listed')
finally:
    proc.terminate()
print('FAILED' if fails else 'ALL PASSED (profiles)', fails)
sys.exit(1 if fails else 0)
