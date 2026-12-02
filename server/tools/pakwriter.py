"""Minimal UE 4.26 pak writer (pak version 11, uncompressed, unencrypted).

The game loads such "_P" patch paks from Content/Paks (and Content/Paks/mods) with higher priority than its own paks,
so a file here overrides the same path in the official paks. Layout written:
  per file: FPakEntry header (53 bytes, offset 0 = relative) + data
  primary index: mount point, entry count, path hash seed, no path-hash index, full directory index (offset/size/sha1),
                 encoded entries, 0 non-encodable entries
  full directory index: { "/": {...}, "sub/dir/": { file name: encoded entry offset } } (parents listed too)
  footer (221 bytes): key guid 0, not encrypted, magic, version 11, index offset/size/sha1, 5 empty compression names
"""
import hashlib, struct

MAGIC = 0x5A6F12E1
VERSION = 11

def _fstr(s):
    b = s.encode('ascii') + b'\0'
    return struct.pack('<i', len(b)) + b

def write_pak(path, mount, files):
    """files: {path relative to the mount ('a.txt' or 'sub/dir/a.txt'): bytes}. mount like '../../../Game/Content/Settings/'."""
    out = bytearray()
    encoded = bytearray()
    dir_map = []
    for name, data in files.items():
        offset = len(out)
        sha = hashlib.sha1(data).digest()
        # FPakEntry (serialized header in the data area; Offset is written as 0)
        out += struct.pack('<qqqI', 0, len(data), len(data), 0) + sha + struct.pack('<BI', 0, 0)
        out += data
        # encoded entry: offset & size fit 32 bits, no compression, not encrypted, block size 0
        flags = (1 << 31) | (1 << 30) | (1 << 29)
        dir_map.append((name, len(encoded)))
        encoded += struct.pack('<III', flags, offset, len(data))
    dirs = {'/': []}
    for name, off in dir_map:
        d, _, fn = name.rpartition('/')
        d = d + '/' if d else '/'
        parts = d.strip('/').split('/') if d != '/' else []
        for i in range(1, len(parts) + 1):                                  # parent directories, as UE lists them
            dirs.setdefault('/'.join(parts[:i]) + '/', [])
        dirs[d].append((fn, off))
    fdi = struct.pack('<i', len(dirs))
    for d, entries in dirs.items():
        fdi += _fstr(d) + struct.pack('<i', len(entries))
        for fn, off in entries:
            fdi += _fstr(fn) + struct.pack('<i', off)
    index_off = len(out)
    # primary index; the FDI follows it and its offset is absolute in the file
    def primary(fdi_off):
        p = _fstr(mount) + struct.pack('<i', len(files)) + struct.pack('<Q', 0)
        p += struct.pack('<I', 0)                                            # no path hash index
        p += struct.pack('<I', 1) + struct.pack('<qq', fdi_off, len(fdi)) + hashlib.sha1(fdi).digest()
        p += struct.pack('<i', len(encoded)) + bytes(encoded)
        p += struct.pack('<i', 0)                                            # non-encodable entries
        return p
    prim = primary(0)
    prim = primary(index_off + len(prim))                                    # same length, real offset
    out += prim + fdi
    out += b'\0' * 16 + b'\0' + struct.pack('<IIqq', MAGIC, VERSION, index_off, len(prim)) + hashlib.sha1(prim).digest()
    out += b'\0' * (32 * 5)
    with open(path, 'wb') as f:
        f.write(out)
    return len(out)
