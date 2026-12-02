"""List mount point, entry count and top-level folders of every pak in a folder (read-only).
usage: python pak_overview.py <paks dir> [name filter]
"""
import glob, os, sys
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sbpak import Pak

flt = sys.argv[2].lower() if len(sys.argv) > 2 else ''
for path in sorted(glob.glob(os.path.join(sys.argv[1], '*.pak'))):
    if flt not in os.path.basename(path).lower():
        continue
    try:
        p = Pak(path)
        tops = Counter((p.mount.replace('../../../', '') + k).split('/')[2] if (p.mount.replace('../../../', '') + k).count('/') > 2 else k for k in p.entries)
        print(f'{os.path.basename(path)}\t{p.mount}\t{len(p.entries)}\t{dict(tops.most_common(6))}')
    except Exception as e:
        print(f'{os.path.basename(path)}\tERROR {e}')
