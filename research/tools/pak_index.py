"""Write a list of every file path in every pak of a build (read-only, index only).
usage: python pak_index.py <Paks dir> <out.txt>
Output lines: <pak name>\t<full path>
"""
import glob, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sbpak import Pak

paks, out = sys.argv[1], sys.argv[2]
n = bad = 0
with open(out, 'w', encoding='utf-8') as f:
    for path in sorted(glob.glob(os.path.join(paks, '**', '*.pak'), recursive=True)):
        try:
            p = Pak(path)
        except Exception as e:
            bad += 1; print('skip', os.path.basename(path), e); continue
        mount = p.mount.replace('../../../', '/')
        for k in p.entries:
            f.write(f'{os.path.basename(path)}\t{mount}{k}\n'); n += 1
print(n, 'paths;', bad, 'paks skipped')
