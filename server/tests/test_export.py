"""Account export relay test, fully local: our own game server plays the "official" server, a fake client logs in
through the export relay, and the relay must pass everything through and save the account.
usage: python tests/test_export.py <captured login blob .bin> <captured messages.jsonl with the client's ReqLogin>
(no -I: the add-on imports mitmproxy)
"""
import asyncio, json, os, socket, struct, subprocess, sys, tempfile, time, zlib
HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(HERE, '..')
data = tempfile.mkdtemp()
os.environ['SNOWPEAK_DATA'] = data
os.environ['EXPORT_RELAY_PORT'] = '15311'
os.environ['SNOWPEAK_ACCOUNTS_HINT'] = data
sys.path.insert(0, SERVER)
import export_addon
from snowpeak import names, pb
assert os.path.abspath(export_addon.DATA) == os.path.abspath(data)
blob, msgs = sys.argv[1], sys.argv[2]
real_login = next(json.loads(l) for l in open(msgs, encoding='utf-8') if json.loads(l)['dir'] == 'C' and json.loads(l)['op'] == 1)
official = tempfile.mkdtemp()                         # the stand-in "official" server has its own data folder
port = 15310
proc = subprocess.Popen([sys.executable, os.path.join(SERVER, 'gameserver.py'), '--port', str(port), '--import', blob],
                        env=dict(os.environ, SNOWPEAK_DATA=official), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
time.sleep(2.5)
def wait_port(p, secs=30):
    end = time.time() + secs
    while time.time() < end:
        try:
            socket.create_connection(('127.0.0.1', p), timeout=1).close(); return True
        except OSError:
            time.sleep(0.3)
    return False

fails = 0
def check(c, m):
    global fails
    print(('PASS ' if c else 'FAIL ') + m); fails += 0 if c else 1

async def main():
    export_addon._upstream['addr'] = ('127.0.0.1', port)
    srv = await asyncio.start_server(export_addon.on_client, '127.0.0.1', 15311)
    def client():
        s = socket.create_connection(('127.0.0.1', 15311), timeout=5)
        body = bytes.fromhex(real_login['body_hex']); hdr = bytes.fromhex(real_login['hdr'])
        s.sendall(hdr[:10] + struct.pack('<I', len(body)) + hdr[14:39] + body)
        s.settimeout(2); buf = b''
        try:
            while True:
                d = s.recv(65536)
                if not d: break
                buf += d
        except socket.timeout:
            pass
        s.close(); return buf
    buf = await asyncio.get_running_loop().run_in_executor(None, client)
    await asyncio.sleep(0.5)
    srv.close()
    return buf

try:
    assert wait_port(port), 'the stand-in server did not start'
    buf = asyncio.run(main())
    ln = struct.unpack_from('<I', buf, 10)[0]; b = buf[39:39 + ln]
    r = pb.decode(zlib.decompress(b) if b[:2] == b'\x78\x9c' else b, pb.RSP_LOGIN)
    check(r['Data']['Pid'] and len(r['Data']['Items']) > 100, 'the client got the full login reply through the relay (unchanged)')
    accs = os.listdir(os.path.join(data, 'accounts')) if os.path.isdir(os.path.join(data, 'accounts')) else []
    exp = os.listdir(os.path.join(data, 'export')) if os.path.isdir(os.path.join(data, 'export')) else []
    check(f'{r["Data"]["Pid"]}.json' in accs and any(f.endswith('.bin') for f in exp), f'account saved: {accs} {exp}')
    from snowpeak.account import Account
    a = Account.load(os.path.join(data, 'accounts', f'{r["Data"]["Pid"]}.json'))
    check(len(a.p['Items']) == len(r['Data']['Items']), 'saved account matches the login reply')
    # server list rewrite (reverse mode, mitmproxy 12: pretty_host is the reverse target, the name comes from TLS)
    servers = [{'platform': 'PC', 'version': '3.6.0', 'host': '162.62.116.156', 'port': 5200}]
    export_addon.fetch_real = lambda host, path: (200, json.dumps(servers).encode())
    class F:
        class request:
            pretty_host = '127.0.0.1'; host_header = '127.0.0.1:9'; path = '/query?version=3.6.0&platform=PC'
        class client_conn:
            sni = names.get('serverlist_eu')
        response = None
    export_addon.SnowpeakExport().request(F)
    out = json.loads(F.response.content)
    check(out[0]['host'] == '127.0.0.1' and out[0]['port'] == 15311 and export_addon._upstream['addr'] == ('162.62.116.156', 5200),
          f'server list: game server swapped for the relay, real one remembered {out}')
    # the first local (guest) login on this PC takes over the exported account
    import base64
    from snowpeak import identity
    proc2 = subprocess.Popen([sys.executable, os.path.join(SERVER, 'gameserver.py'), '--port', '15312'],
                             env=dict(os.environ, SNOWPEAK_DATA=data), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    assert wait_port(15312), 'the offline server did not start'
    try:
        acc, first = identity.login('guest', 'new-pc-device')
        tok = base64.b64encode(json.dumps({'authToken': acc['token'], 'uid': str(acc['uid'])}).encode()).decode()
        body = pb.encode({'Provider': names.get('provider'), 'Token': tok}, {1: ('Provider', 's', None), 2: ('Token', 's', None)})
        hdr = bytes.fromhex(real_login['hdr'])
        s = socket.create_connection(('127.0.0.1', 15312), timeout=5)
        s.sendall(hdr[:10] + struct.pack('<I', len(body)) + hdr[14:39] + body)
        s.settimeout(2); buf2 = b''
        try:
            while True:
                d = s.recv(65536)
                if not d: break
                buf2 += d
        except socket.timeout:
            pass
        s.close()
        ln = struct.unpack_from('<I', buf2, 10)[0]; b2 = buf2[39:39 + ln]
        r2 = pb.decode(zlib.decompress(b2) if b2[:2] == bytes([0x78, 0x9c]) else b2, pb.RSP_LOGIN)
        check(r2['Data']['Pid'] == r['Data']['Pid'] and len(r2['Data']['Items']) > 100,
              f'first local login on this PC gets the exported account (pid {r2["Data"]["Pid"]})')
        check(str(r['Data']['Pid']) in identity.claimed_pids(), 'and is linked to it from now on')
    finally:
        proc2.terminate()
finally:
    proc.terminate()
print('FAILED' if fails else 'ALL PASSED (export)', fails)
sys.exit(1 if fails else 0)
