"""mitmproxy add-on for Export-Account.bat: save your own account while you log in to the official server normally.

Run by server/export_account.ps1 (which points only the four server-list host names at this PC, see SERVERLIST_HOSTS,
and removes that again afterwards). What it does:
- answers the game's server-list request (the official serverlist /query) by fetching
  the real list from the real address (resolved before the hosts change: SNOWPEAK_REAL_IPS) and changing only the
  game-server address to a local relay;
- the relay (127.0.0.1:EXPORT_RELAY_PORT) passes every byte unchanged between the game and the official game server,
  and keeps a copy of the login reply (op 2 RspLogin = your whole account) when it goes by:
  server/data/export/login_<time>_<pid>.bin, imported as server/data/accounts/<pid>.json (an existing file is backed up).
The server-list name comes from the TLS server name (mitmproxy reverse mode reports its own target otherwise); a /query
without a recognisable name uses SNOWPEAK_EXPORT_HOST (default the European list). Every request is logged with the
names seen.
Nothing else is touched: the publisher login goes to its own addresses, and nothing is sent anywhere else.
"""
import asyncio, http.client, json, os, socket, ssl, struct, sys, time, zlib
from mitmproxy import http as mhttp

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from snowpeak import names  # noqa: E402
DATA = os.environ.get('SNOWPEAK_DATA', os.path.join(HERE, 'data'))
EXPORT = os.path.join(DATA, 'export')
STATUS = os.environ.get('SNOWPEAK_EXPORT_STATUS', '')
RELAY_PORT = int(os.environ.get('EXPORT_RELAY_PORT', '5200'))
REAL_IPS = json.loads(os.environ.get('SNOWPEAK_REAL_IPS', '{}'))      # host -> ip, resolved before the hosts change
HEADER = 39
_upstream = {}                                                         # the real game server from the last server list

def status(msg):
    print('EXPORT ' + msg, flush=True)
    if STATUS:
        try:
            open(STATUS, 'w', encoding='utf-8').write(msg)
        except OSError:
            pass

def fetch_real(host, path):
    ip = REAL_IPS.get(host)
    if not ip:
        raise RuntimeError(f'no real address for {host}')
    ctx = ssl.create_default_context()
    raw = socket.create_connection((ip, 443), timeout=15)
    tls = ctx.wrap_socket(raw, server_hostname=host)
    conn = http.client.HTTPSConnection(host, 443, timeout=15)
    conn.sock = tls
    conn.request('GET', path, headers={'Host': host, 'User-Agent': 'Snowpeak-Export'})
    r = conn.getresponse()
    return r.status, r.read()

def save_login(body, flags):
    if flags & 2:
        body = zlib.decompress(body)
    os.makedirs(EXPORT, exist_ok=True)
    from snowpeak import pb
    from snowpeak.account import Account
    login = pb.decode(body, pb.RSP_LOGIN)
    pid = login['Data']['Pid']
    blob = os.path.join(EXPORT, f'login_{time.strftime("%Y%m%d-%H%M%S")}_{pid}.bin')
    open(blob, 'wb').write(body)
    accounts = os.path.join(DATA, 'accounts')
    target = os.path.join(accounts, f'{pid}.json')
    if os.path.exists(target):
        os.replace(target, f'{target}.bak-{time.strftime("%Y%m%d-%H%M%S")}-before-export')
    acc = Account.import_blob(blob, accounts)
    p = acc.p
    status(f'SAVED {p.get("Name")} (level {p.get("Level")}, {len(p.get("Items", []))} items) -> {target}')

async def pipe(reader, writer, watch=False):
    buf = b''
    try:
        while True:
            chunk = await reader.read(65536)
            if not chunk:
                break
            writer.write(chunk)
            await writer.drain()
            if watch:
                buf += chunk
                while len(buf) >= HEADER:
                    op = struct.unpack_from('<H', buf, 2)[0]
                    blen = struct.unpack_from('<I', buf, 10)[0]
                    flags = struct.unpack_from('<I', buf, 14)[0]
                    if len(buf) < HEADER + blen:
                        break
                    if op == 2:
                        try:
                            save_login(buf[HEADER:HEADER + blen], flags)
                        except Exception as e:
                            status(f'ERROR the login reply could not be saved: {e!r}')
                        watch = False
                        buf = b''
                        break
                    buf = buf[HEADER + blen:]
    except (ConnectionError, asyncio.IncompleteReadError):
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass

async def on_client(creader, cwriter):
    up = _upstream.get('addr')
    if not up:
        status('ERROR the game connected before asking for the server list; restart the game')
        cwriter.close(); return
    status('connected to the official server, waiting for your login...')
    sreader, swriter = await asyncio.open_connection(*up)
    await asyncio.gather(pipe(creader, swriter), pipe(sreader, cwriter, watch=True))

FALLBACK_HOST = os.environ.get('SNOWPEAK_EXPORT_HOST') or names.get('serverlist_eu')

def request_host(flow):
    """The name the game asked for: the TLS server name, else the Host header (kept by keep_host_header=true). In
    reverse mode mitmproxy replaces both pretty_host and, without keep_host_header, the Host header with the reverse
    target (127.0.0.1:9 here)."""
    h = getattr(flow.client_conn, 'sni', None) or flow.request.host_header or flow.request.pretty_host
    return h.split(':')[0] if h and not h.startswith('[') else (h or '')

class SnowpeakExport:
    async def running(self):
        self.server = await asyncio.start_server(on_client, '127.0.0.1', RELAY_PORT)
        status('ready: start the game from Steam and log in')

    def request(self, flow: mhttp.HTTPFlow):
        host = request_host(flow)
        status(f'request {flow.request.path[:60]} sni={getattr(flow.client_conn, "sni", None)} '
               f'host_header={flow.request.host_header} -> {host}')
        if 'serverlist' not in host and flow.request.path.startswith('/query'):
            host = FALLBACK_HOST
            status(f'server list asked without its name: using {host}')
        if 'serverlist' not in host:
            flow.response = mhttp.Response.make(404, b'', {'Content-Type': 'text/plain'})
            return
        try:
            code, body = fetch_real(host, flow.request.path)
            servers = json.loads(body)
            for s in servers:
                if s.get('host') and s.get('port'):
                    _upstream['addr'] = (s['host'], int(s['port']))
                    s['host'], s['port'] = '127.0.0.1', RELAY_PORT
            status(f'server list from {host}: game server {_upstream.get("addr")}')
            flow.response = mhttp.Response.make(code, json.dumps(servers).encode(), {'Content-Type': 'text/plain; charset=utf-8'})
        except Exception as e:
            status(f'ERROR server list: {e!r}')
            flow.response = mhttp.Response.make(502, b'', {'Content-Type': 'text/plain'})

addons = [SnowpeakExport()]
