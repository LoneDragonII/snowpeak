"""Smoke test: replay the captured client login + a few CallGS against the local game server.
usage: python -I test_client.py [host] [port]
"""
import json, os, socket, struct, sys, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
cap = os.path.join(HERE, '..', '..', 'research', 'captures', 'session3_5200', 'stream201', 'messages.jsonl')
client = [json.loads(l) for l in open(cap, encoding='utf-8') if json.loads(l)['dir'] == 'C']
host = sys.argv[1] if len(sys.argv) > 1 else '127.0.0.1'
port = int(sys.argv[2]) if len(sys.argv) > 2 else 5200
s = socket.create_connection((host, port), timeout=5)

def recv_all(timeout=1.0):
    s.settimeout(timeout); buf = b''
    try:
        while True:
            d = s.recv(65536)
            if not d: break
            buf += d
    except socket.timeout:
        pass
    out, i = [], 0
    while i + 39 <= len(buf):
        op = struct.unpack_from('<H', buf, i + 2)[0]; ln = struct.unpack_from('<I', buf, i + 10)[0]
        body = buf[i+39:i+39+ln]
        if body[:2] == b'\x78\x9c': body = zlib.decompress(body)
        out.append((op, len(body), body[:40])); i += 39 + ln
    return out

for m in client[:8]:
    s.sendall(bytes.fromhex(m['hdr']) + bytes.fromhex(m['body_hex']))
    r = recv_all(0.6)
    print(f'sent op {m["op"]:#x} -> {len(r)} msgs:', [(hex(o), n) for o, n, _ in r][:12])
