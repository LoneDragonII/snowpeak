"""List every server call the 3.6 client makes (me:CallGS("Name", ...)) and every server->client
script handler it registers (s2c.Register("Name", ...) style), from the extracted Lua scripts.

usage: python -I list_rpcs.py <Script dir> <out.md>
"""
import os, re, sys
from collections import defaultdict

S, out = sys.argv[1], sys.argv[2]
call = re.compile(r'''CallGS\(\s*["']([\w.]+)["']''')
reg = re.compile(r'''(?:s2c|S2C)\.Register\(\s*["']([\w.]+)["']''')
calls, regs = defaultdict(set), defaultdict(set)
for root, _, files in os.walk(S):
    for f in files:
        if not f.endswith('.lua'):
            continue
        p = os.path.join(root, f); rel = os.path.relpath(p, S)
        t = open(p, encoding='utf-8', errors='replace').read()
        for m in call.finditer(t):
            calls[m.group(1)].add(rel)
        for m in reg.finditer(t):
            regs[m.group(1)].add(rel)
L = [f'# Client <-> server script API (3.6 Lua)\n', f'{len(calls)} CallGS names, {len(regs)} registered server->client handlers.\n',
     '| CallGS name | has s2c handler | client files |', '|---|---|---|']
for n in sorted(calls):
    L.append(f'| {n} | {"yes" if n in regs else ""} | {", ".join(sorted(calls[n]))[:200]} |')
L += ['\n## s2c handlers without a matching CallGS name (pushes)\n']
L += [f'- {n} ({", ".join(sorted(regs[n]))[:150]})' for n in sorted(set(regs) - set(calls))]
open(out, 'w', encoding='utf-8').write('\n'.join(L) + '\n')
print(len(calls), 'calls', len(regs), 'handlers')
