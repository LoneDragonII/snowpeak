"""Read-only (UE 4.26, pak v11/v12) pak lister / extractor.

usage:
  python sbpak.py list <pak> [filter]
  python sbpak.py extract <pak> <out_dir> [filter]      (filter = substring of the path, case-insensitive)
Needs aes_master.txt and lua_key.txt in research/gamedata (or the folder in SNOWPEAK_KEYS). Never writes to the pak.
Game specifics (CUE4Parse): index offset ^ 0x1C1D1E1F, entry offset ^ 0x1F1E1D1C,
per-pak key = AES-ECB(master, md5hex(lower(pak stem))). Lua files are additionally AES-ECB encrypted with
a fixed key (only whole 16-byte blocks; the tail is plain); `extract` decrypts them.
"""
import hashlib, io, os, struct, sys, zlib
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

HERE = os.path.dirname(os.path.abspath(__file__))
KEYS = os.environ.get('SNOWPEAK_KEYS', os.path.join(HERE, '..', 'gamedata'))
# keys are NOT shipped: aes_master.txt = hex master key found in your own Game.exe with find_aes.py;
# lua_key.txt = the 32-char Lua file key (published in CUE4Parse)
MASTER = bytes.fromhex(open(os.path.join(KEYS, 'aes_master.txt')).read().strip().replace('0x', ''))
LUA_KEY = open(os.path.join(KEYS, 'lua_key.txt')).read().strip().encode()

def ecb(key, data, enc=False):
    c = Cipher(algorithms.AES(key), modes.ECB())
    return (c.encryptor() if enc else c.decryptor()).update(data)

class R:
    def __init__(self, b): self.b, self.p = b, 0
    def u8(self): v = self.b[self.p]; self.p += 1; return v
    def u32(self): v = struct.unpack_from('<I', self.b, self.p)[0]; self.p += 4; return v
    def i32(self): v = struct.unpack_from('<i', self.b, self.p)[0]; self.p += 4; return v
    def u64(self): v = struct.unpack_from('<Q', self.b, self.p)[0]; self.p += 8; return v
    def raw(self, n): v = self.b[self.p:self.p+n]; self.p += n; return v
    def fstr(self):
        n = self.i32()
        if n == 0: return ''
        if n < 0:
            s = self.raw(-n * 2).decode('utf-16-le')
        else:
            s = self.raw(n).decode('utf-8', 'replace')
        return s.rstrip('\0')

class Pak:
    def __init__(self, path):
        self.path = path
        self.f = open(path, 'rb')
        size = os.path.getsize(path)
        self.f.seek(size - 400); tail = self.f.read()
        i = tail.rfind(struct.pack('<I', 0x5A6F12E1))
        self.encrypted_index = tail[i-1]
        self.version, off, isz = struct.unpack_from('<IQQ', tail, i + 4)
        names = tail[i + 4 + 4 + 8 + 8 + 20:]
        self.comp = ['None'] + [names[k:k+32].split(b'\0')[0].decode() for k in range(0, 160, 32) if names[k:k+32].strip(b'\0')]
        self.snow = self.version == 12 or self.encrypted_index
        if self.version == 12:
            off ^= 0x1C1D1E1F
        stem = os.path.splitext(os.path.basename(path))[0].lower()
        self.key = ecb(MASTER, hashlib.md5(stem.encode()).hexdigest().encode(), enc=True)
        idx = self.read(off, isz, self.encrypted_index)
        r = R(idx)
        self.mount = r.fstr()
        self.count = r.i32()
        r.u64()  # path hash seed
        if r.u32():
            r.u64(); r.u64(); r.raw(20)
        self.entries = {}
        if r.u32():
            fdi_off, fdi_size = r.u64(), r.u64(); r.raw(20)
        else:
            fdi_off = None
        enc_size = r.i32()
        self.encoded = r.raw(enc_size)
        nfiles = r.i32()  # non-encodable entries
        self.unencodable = []
        for _ in range(nfiles):
            self.unencodable.append(self.read_full_entry(r))
        if fdi_off is None:
            raise SystemExit('no full directory index')
        fdi = R(self.read(fdi_off, fdi_size, self.encrypted_index))
        for _ in range(fdi.i32()):
            d = fdi.fstr()
            for _ in range(fdi.i32()):
                fn = fdi.fstr(); loc = fdi.i32()
                self.entries[(d + fn).lstrip('/')] = loc

    def read(self, off, size, enc):
        self.f.seek(off)
        if enc:
            n = (size + 15) & ~15
            return ecb(self.key, self.f.read(n))[:size]
        return self.f.read(size)

    def read_full_entry(self, r):
        off, size, usize = r.u64(), r.u64(), r.u64()
        cm = r.u32(); r.raw(20)
        blocks = []
        if cm:
            for _ in range(r.u32()):
                blocks.append((r.u64(), r.u64()))
        enc = r.u8(); bs = r.u32()
        return dict(offset=off, size=size, usize=usize, comp=cm, blocks=blocks, enc=enc, abs_blocks=False)

    def decode(self, loc):
        if loc < 0:
            return self.unencodable[-loc - 1]
        r = R(self.encoded); r.p = loc
        v = r.u32()
        bs = (v & 0x3f) << 11
        if (v & 0x3f) == 0x3f:
            bs = r.u32()
        nblocks = (v >> 6) & 0xffff
        enc = (v >> 22) & 1
        cm = (v >> 23) & 0x3f
        off = r.u32() if v & (1 << 31) else r.u64()
        usize = r.u32() if v & (1 << 30) else r.u64()
        size = (r.u32() if v & (1 << 29) else r.u64()) if cm else usize
        if self.version == 12:
            off ^= 0x1F1E1D1C
        hdr = 8 + 8 + 8 + 4 + 20 + 1 + 4 + ((4 + 16 * nblocks) if cm else 0)
        blocks = []
        if cm:
            if nblocks == 1 and not enc:
                blocks = [(hdr, hdr + size)]
            else:
                start = hdr
                for _ in range(nblocks):
                    bsz = r.u32()
                    blocks.append((start, start + bsz))
                    start += (bsz + 15) & ~15 if enc else bsz
        return dict(offset=off, size=size, usize=usize, comp=cm, blocks=blocks, enc=enc, hdr=hdr)

    def data(self, path):
        e = self.decode(self.entries[path])
        if not e['comp']:
            hdr = e.get('hdr', 53)
            return self.read(e['offset'] + hdr, e['size'], e['enc'])
        out = bytearray()
        method = self.comp[e['comp']]
        for s, t in e['blocks']:
            raw = self.read(e['offset'] + s, t - s, e['enc'])
            if method.lower() == 'zlib':
                out += zlib.decompress(raw)
            else:
                raise NotImplementedError(f'compression {method}')
        return bytes(out[:e['usize']])

def lua_decrypt(b):
    n = len(b) - len(b) % 16
    return ecb(LUA_KEY, b[:n]) + b[n:]

if __name__ == '__main__':
    cmd, pak = sys.argv[1], sys.argv[2]
    p = Pak(pak)
    flt = (sys.argv[4] if cmd == 'extract' and len(sys.argv) > 4 else sys.argv[3] if cmd == 'list' and len(sys.argv) > 3 else '').lower()
    if cmd == 'list':
        print(f'# {os.path.basename(pak)} v{p.version} mount={p.mount} entries={len(p.entries)} comp={p.comp}')
        for k in sorted(p.entries):
            if flt in k.lower():
                e = p.decode(p.entries[k])
                print(f'{e["usize"]:>10} {k}')
    elif cmd == 'extract':
        out = sys.argv[3]; n = 0; errs = 0
        for k in sorted(p.entries):
            if flt and flt not in k.lower():
                continue
            try:
                b = p.data(k)
                if k.lower().endswith('.lua'):
                    b = lua_decrypt(b)
                dst = os.path.join(out, (p.mount.replace('../../../', '') + k).replace('/', os.sep))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                open(dst, 'wb').write(b); n += 1
            except Exception as ex:
                errs += 1
                if errs < 5: print('ERR', k, ex)
        print('extracted', n, 'errors', errs)
