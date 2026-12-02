"""Build server/data/replay.json from decoded 5200 captures (research/captures/*/messages.jsonl).

Output:
  login:   server messages sent after the client's login (op 1) up to its first CallGS (op 7),
           taken from the LAST file given (use the capture whose login blob is the seed save).
           The op-2 body itself is replaced by the seed save at runtime.
  rpc:     {name: body_hex of the server's op-0x03f2 (NtfScript) push carrying that name}  (latest wins)
  ops:     {"<client op>": [server responses]} for simple request/response ops (op+1 replies), latest wins
           op 25 (gacha record) is keyed "25:<pool tag>".
usage: python -I build_replay.py <messages.jsonl> [...]   (oldest first; last = seed login capture)
Contains account data: local only.
"""
import json, os, sys

def name_of(body):
    if len(body) > 2 and body[0] == 0x0a and body[1] < 0x80:
        try:
            s = body[2:2 + body[1]].decode()
            return s if s.replace('_', '').isalnum() else None
        except UnicodeDecodeError:
            return None
    return None

rpc, ops, login = {}, {}, []
for path in sys.argv[1:]:
    msgs = [json.loads(l) for l in open(path, encoding='utf-8')]
    msgs.sort(key=lambda m: (m['t'], 0 if m['dir'] == 'C' else 1))
    # named NtfScript results
    for m in msgs:
        if m['dir'] == 'S' and m['op'] == 0x3f2:
            n = name_of(bytes.fromhex(m['body_hex']) if not m['zlib'] else b'')
            if m['zlib']:
                import zlib
                n = name_of(bytes.fromhex(m['body_hex']))
            if n:
                rpc[n] = m['body_hex']
    # simple ops: client op X answered by server op X+1 (first one after it)
    for i, m in enumerate(msgs):
        if m['dir'] != 'C' or m['op'] in (0, 1, 7, 0x3f3):
            continue
        want = m['op'] + 1
        key = str(m['op'])
        if m['op'] == 25:
            key += ':' + (name_of(bytes.fromhex(m['body_hex'])) or '')
        resp = [x for x in msgs[i+1:] if x['dir'] == 'S' and x['op'] == want][:1]
        if resp:
            ops[key] = [{'op': r['op'], 'body_hex': r['body_hex'], 'zlib': r['zlib']} for r in resp]
    # login window (last file wins)
    t_login = next((m['t'] for m in msgs if m['dir'] == 'C' and m['op'] == 1), None)
    t_call = next((m['t'] for m in msgs if m['dir'] == 'C' and m['op'] == 7), None)
    if t_login is not None:
        login = [{'op': m['op'], 'body_hex': m['body_hex'], 'zlib': m['zlib']} for m in msgs
                 if m['dir'] == 'S' and t_login <= m['t'] and (t_call is None or m['t'] <= t_call + 0.05)
                 and m['op'] not in (0x8,)]

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'replay.json')
os.makedirs(os.path.dirname(out), exist_ok=True)
json.dump({'login': login, 'rpc': rpc, 'ops': ops}, open(out, 'w'), indent=0)
print('login msgs:', [hex(m['op']) for m in login])
print('rpc results:', len(rpc), sorted(rpc))
print('ops:', sorted(ops))
