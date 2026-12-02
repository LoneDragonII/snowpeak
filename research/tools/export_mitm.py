"""Export mitmproxy flow files into a browsable mirror.

usage: python -I export_mitm.py <out_dir> <flows.mitm> [more.mitm ...]

Writes, per HTTP flow:
  <out_dir>/<host>/<path>[__<n>]          response body (decoded: gzip/br/zstd removed)
  <out_dir>/_index.tsv                     time, method, status, url, size, content-type, saved path
  <out_dir>/_requests/<n>.txt              request line, headers and body (holds tokens: local only)
Raw TCP flows (e.g. port 5200) are listed in _index.tsv but not exported here;
the pcap + parse5200.py handle those.
"""
import os, re, sys
from mitmproxy import io, http, tcp
from mitmproxy.exceptions import FlowReadException

out = sys.argv[1]
os.makedirs(os.path.join(out, '_requests'), exist_ok=True)
index = open(os.path.join(out, '_index.tsv'), 'w', encoding='utf-8')
index.write('n\ttime\tmethod\tstatus\turl\tbytes\tcontent_type\tsaved\n')
seen = {}
n = 0


def safe(part):
    part = re.sub(r'[<>:"\\|?*\x00-\x1f]', '_', part)
    return part[:120] or '_'


for path in sys.argv[2:]:
    with open(path, 'rb') as f:
        try:
            for flow in io.FlowReader(f).stream():
                n += 1
                if isinstance(flow, http.HTTPFlow):
                    req, resp = flow.request, flow.response
                    host = req.pretty_host
                    upath = req.path.split('?', 1)[0].strip('/') or '_root'
                    rel = os.path.join(safe(host), *[safe(p) for p in upath.split('/')])
                    k = seen.get(rel, 0); seen[rel] = k + 1
                    if k:
                        rel += f'__{k}'
                    saved = ''
                    if resp is not None and resp.raw_content is not None:
                        full = os.path.join(out, rel)
                        os.makedirs(os.path.dirname(full), exist_ok=True)
                        try:
                            body = resp.get_content(strict=False)
                        except Exception:
                            body = resp.raw_content
                        with open(full, 'wb') as fo:
                            fo.write(body or b'')
                        saved = rel
                    with open(os.path.join(out, '_requests', f'{n}.txt'), 'wb') as fo:
                        fo.write(f'{req.method} {req.pretty_url}\n'.encode())
                        for hk, hv in req.headers.items():
                            fo.write(f'{hk}: {hv}\n'.encode())
                        fo.write(b'\n' + (req.get_content(strict=False) or b''))
                        if resp is not None:
                            fo.write(f'\n\n--- response {resp.status_code}\n'.encode())
                            for hk, hv in resp.headers.items():
                                fo.write(f'{hk}: {hv}\n'.encode())
                    index.write('\t'.join(str(x) for x in [
                        n, req.timestamp_start, req.method, resp.status_code if resp else '',
                        req.pretty_url[:300], len(resp.raw_content or b'') if resp else '',
                        resp.headers.get('content-type', '') if resp else '', saved]) + '\n')
                elif isinstance(flow, tcp.TCPFlow):
                    addr = flow.server_conn.address
                    total = sum(len(m.content) for m in flow.messages)
                    index.write(f'{n}\t{flow.timestamp_created}\tTCP\t\t{addr[0]}:{addr[1]}\t{total}\t\t\n')
        except FlowReadException as e:
            print('read error in', path, e)
index.close()
print('flows:', n)
