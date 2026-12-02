import sys, zlib, struct, re, json
from collections import Counter

HDR = 39
rows = [l.rstrip('\n').split('\t') for l in open(sys.argv[1], encoding='ascii') if l.strip()]

# reassemble each direction by relative TCP seq, report gaps
segs = {'C': {}, 'S': {}}
for t, sport, seq, payload in rows:
    d = 'S' if sport == '5200' else 'C'
    segs[d].setdefault(int(seq), (float(t), bytes.fromhex(payload)))

streams = {}
for d, m in segs.items():
    buf = bytearray(); times = []
    expect = None; gaps = 0
    for seq in sorted(m):
        t, p = m[seq]
        if expect is not None and seq > expect:
            gaps += 1
            print(f'[{d}] GAP at seq {expect}..{seq} ({seq-expect} bytes missing) t={t:.2f}')
            buf += b'\0' * (seq - expect)
        if expect is not None and seq < expect:
            p = p[expect - seq:]
            if not p: continue
        times.append((len(buf), t))
        buf += p
        expect = seq + len(m[seq][1]) if expect is None or seq + len(m[seq][1]) > expect else expect
    streams[d] = (bytes(buf), times)
    print(f'[{d}] {len(buf)} bytes, {gaps} gaps')

def t_at(times, off):
    r = times[0][1]
    for o, t in times:
        if o > off: break
        r = t
    return r

names = Counter()
for d, (buf, times) in streams.items():
    print('=== direction', 'client->server' if d == 'C' else 'server->client')
    i = n = 0
    while i + HDR <= len(buf):
        hdr = buf[i:i+HDR]
        if hdr[:2] != b'\x01\x1f':
            print(f'  lost sync at {i}: {hdr[:8].hex()}'); break
        op = struct.unpack_from('<H', hdr, 2)[0]
        ln = struct.unpack_from('<I', hdr, 10)[0]
        seqno = struct.unpack_from('<I', hdr, 14)[0]
        body = buf[i+HDR:i+HDR+ln]
        kind = ''
        if body[:2] == b'\x78\x9c':
            try:
                body = zlib.decompress(body); kind = 'zlib'
            except Exception:
                kind = 'zlib-err'
        name = ''
        if body[:1] == b'\x0a' and len(body) > 2 and body[1] < 0x80:
            cand = body[2:2+body[1]]
            if re.fullmatch(rb'[A-Za-z0-9_]+', cand): name = cand.decode()
        names[(d, op, name)] += 1
        strs = [s.decode()[:70] for s in re.findall(rb'[\x20-\x7e]{6,}', body)[:3]]
        if 'authToken' in ''.join(strs) or 'eyJ' in ''.join(strs):
            strs = ['<login payload, token redacted>']
        print(f'  #{n:3} t={t_at(times,i):7.2f} op=0x{op:04x} seq=0x{seqno:08x} len={ln:6} {kind:8} {name:35} {strs if not name else strs[1:2]}')
        i += HDR + ln; n += 1
    print('  leftover', len(buf) - i)

print('=== opcode / rpc summary')
for (d, op, name), c in sorted(names.items()):
    print(f'  {d} op=0x{op:04x} x{c:3} {name}')

# full dump for later emulator work (local only; contains account data)
if len(sys.argv) > 2:
    import os
    out = sys.argv[2]; os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, 'messages.jsonl'), 'w', encoding='utf-8') as fo:
        for d, (buf, times) in streams.items():
            i = n = 0
            while i + HDR <= len(buf):
                hdr = buf[i:i+HDR]
                op = struct.unpack_from('<H', hdr, 2)[0]; ln = struct.unpack_from('<I', hdr, 10)[0]
                raw = buf[i+HDR:i+HDR+ln]; body = raw; z = False
                if raw[:2] == b'\x78\x9c':
                    body = zlib.decompress(raw); z = True
                fo.write(json.dumps({'dir': d, 'n': n, 't': t_at(times, i), 'op': op, 'hdr': hdr.hex(), 'zlib': z, 'body_hex': body.hex()}) + '\n')
                if op == 2 and d == 'S':
                    open(os.path.join(out, 'login_response_op2.bin'), 'wb').write(body)
                i += HDR + ln; n += 1
