"""Read UE4 pak footers (read-only) and report version / index encryption / key GUID.

usage: python -I pakinfo.py <pak or dir> [...]
"""
import os, struct, sys, glob

MAGIC = 0x5A6F12E1

def footer(path):
    size = os.path.getsize(path)
    with open(path, 'rb') as f:
        f.seek(max(0, size - 400))
        tail = f.read()
    i = tail.rfind(struct.pack('<I', MAGIC))
    if i < 0:
        return None
    # UE4.25+ footer: guid(16) bEncryptedIndex(1) magic(4) version(4) indexOffset(8) indexSize(8) hash(20) [compression names]
    guid = tail[i-17:i-1]
    enc = tail[i-1]
    ver, off, isz = struct.unpack_from('<IQQ', tail, i + 4)
    return {'version': ver, 'encrypted_index': enc, 'key_guid': guid.hex(), 'index_offset': off, 'index_size': isz, 'size': size}

paths = []
for a in sys.argv[1:]:
    paths += sorted(glob.glob(os.path.join(a, '**', '*.pak'), recursive=True)) if os.path.isdir(a) else [a]
from collections import Counter
c = Counter()
for p in paths:
    r = footer(p)
    if r is None:
        print('NO FOOTER', p); continue
    c[(r['version'], r['encrypted_index'], r['key_guid'])] += 1
    if len(sys.argv) > 2 or len(paths) < 15:
        print(os.path.basename(p), r)
print('summary (version, encrypted_index, key_guid) -> count')
for k, n in c.most_common():
    print(' ', k, n)
