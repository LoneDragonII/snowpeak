"""Find the pak master AES-256 key in Game.exe (read-only).

Pak specifics (from CUE4Parse):
  - footer IndexOffset is XORed with 0x1C1D1E1F; entry offsets with 0x1F1E1D1C
  - per-pak key = AES-ECB-encrypt(master, ascii(md5hex(lower(pak name without .pak))))  (32 bytes)
Candidates = runs of 8 `mov dword [..], imm32` (how UE builds the key on the stack).
A candidate is right when the decrypted index starts with an FString mount point "../../../".

usage: python find_aes.py <Game.exe> <some.pak>
"""
import hashlib, os, re, struct, sys
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

def aes_ecb(key, data, enc=False):
    c = Cipher(algorithms.AES(key), modes.ECB())
    return (c.encryptor() if enc else c.decryptor()).update(data)

def pak_key(master, pak_path):
    name = os.path.splitext(os.path.basename(pak_path))[0].lower()
    return aes_ecb(master, hashlib.md5(name.encode()).hexdigest().encode(), enc=True)

def index_first_block(pak):
    size = os.path.getsize(pak)
    with open(pak, 'rb') as f:
        f.seek(size - 400); tail = f.read()
        i = tail.rfind(struct.pack('<I', 0x5A6F12E1))
        ver, off, isz = struct.unpack_from('<IQQ', tail, i + 4)
        off ^= 0x1C1D1E1F
        f.seek(off); return f.read(32)

if __name__ == '__main__':
    exe = open(sys.argv[1], 'rb').read()
    pak = sys.argv[2]
    blk = index_first_block(pak)
    pat = re.compile(rb'\xC7(?:[\x40-\x47][\x00-\xff]|[\x80-\x87][\x00-\xff]{4}|\x44\x24[\x00-\xff]|\x84\x24[\x00-\xff]{4}|\x45[\x00-\xff])(.{4})', re.S)
    imms = [(m.start(), m.group(1)) for m in pat.finditer(exe)]
    tried = 0
    for j in range(len(imms) - 7):
        run = imms[j:j+8]
        if run[-1][0] - run[0][0] > 160:
            continue
        key = b''.join(x[1] for x in run)
        if len(set(key)) < 16:
            continue
        tried += 1
        d = aes_ecb(pak_key(key, pak), blk)
        if d[4:13] == b'../../../':
            print('FOUND master key at', hex(run[0][0]), '0x' + key.hex().upper())
            print('index starts:', d)
            break
    else:
        print('not found; candidates tried', tried)
