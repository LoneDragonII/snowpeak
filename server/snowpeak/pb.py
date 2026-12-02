"""Tiny schema-driven protobuf codec (proto3 wire format) for the game protocol.

A schema is {field_number: (name, kind, sub)} where kind is one of:
  'u'  varint (uint32/uint64/enum/bool)      'i' varint, signed int32 (negative = 10-byte varint)
  's'  string                                 'b' bytes (kept as hex in JSON)
  'm'  message (sub = schema)                 'rm' repeated message
  'pu' packed repeated varint                 'map' map (sub = (key_kind, value_kind, value_schema|None))
Unknown fields are kept under "_unknown" as [field, wiretype, value/hex] so re-encoding loses nothing.
Field numbers come from observed traffic and MikuSB's proto definitions (MIT, https://github.com/MikuLeaks/MikuSB).
"""

def _varint(b, i):
    r = s = 0
    while True:
        c = b[i]; i += 1
        r |= (c & 0x7f) << s; s += 7
        if c < 0x80:
            return r, i

def _enc_varint(v):
    if v < 0:
        v += 1 << 64
    out = bytearray()
    while True:
        c = v & 0x7f; v >>= 7
        if v:
            out.append(c | 0x80)
        else:
            out.append(c)
            return bytes(out)

def raw_fields(b):
    i, out = 0, []
    while i < len(b):
        key, i = _varint(b, i)
        f, wt = key >> 3, key & 7
        if wt == 0:
            v, i = _varint(b, i)
        elif wt == 2:
            n, i = _varint(b, i); v = b[i:i+n]; i += n
        elif wt == 5:
            v = b[i:i+4]; i += 4
        elif wt == 1:
            v = b[i:i+8]; i += 8
        else:
            raise ValueError(f'wire type {wt}')
        out.append((f, wt, v))
    return out

def _scalar(kind, wt, v):
    if kind == 'u':
        return v
    if kind == 'i':
        return v - (1 << 64) if v >= 1 << 63 else v
    if kind == 's':
        return v.decode('utf-8', 'replace')
    if kind == 'b':
        return v.hex()
    raise ValueError(kind)

def decode(b, schema):
    out = {}
    for f, wt, v in raw_fields(b):
        spec = schema.get(f)
        if spec is None:
            out.setdefault('_unknown', []).append([f, wt, v.hex() if isinstance(v, bytes) else v])
            continue
        name, kind, sub = spec
        if kind == 'm':
            out[name] = decode(v, sub)
        elif kind == 'rm':
            out.setdefault(name, []).append(decode(v, sub))
        elif kind == 'pu':
            lst = out.setdefault(name, [])
            if wt == 2:
                i = 0
                while i < len(v):
                    x, i = _varint(v, i); lst.append(x)
            else:
                lst.append(v)
        elif kind == 'map':
            kk, vk, vs = sub
            k = val = None
            for ff, wwt, vv in raw_fields(v):
                if ff == 1:
                    k = _scalar(kk, wwt, vv)
                elif ff == 2:
                    val = decode(vv, vs) if vk == 'm' else _scalar(vk, wwt, vv)
            if k is None:
                k = 0 if kk in ('u', 'i') else ''
            if val is None:
                val = {} if vk == 'm' else (0 if vk in ('u', 'i') else '')
            out.setdefault(name, {})[str(k) if kk in ('u', 'i') else k] = val
        else:
            out[name] = _scalar(kind, wt, v)
    return out

def _key(f, wt):
    return _enc_varint(f << 3 | wt)

def _enc_scalar(f, kind, v):
    if kind in ('u', 'i'):
        return _key(f, 0) + _enc_varint(int(v))
    if kind == 's':
        b = v.encode('utf-8'); return _key(f, 2) + _enc_varint(len(b)) + b
    if kind == 'b':
        b = bytes.fromhex(v); return _key(f, 2) + _enc_varint(len(b)) + b
    raise ValueError(kind)

def encode(obj, schema):
    by_name = {spec[0]: (f, spec) for f, spec in schema.items()}
    parts = []
    for name, val in obj.items():
        if name == '_unknown':
            continue
        f, (_, kind, sub) = by_name[name]
        parts.append((f, name, kind, sub, val))
    for u in obj.get('_unknown', []):
        parts.append((u[0], None, ('raw', u[1]), None, u[2]))
    parts.sort(key=lambda p: p[0])
    out = bytearray()
    for f, name, kind, sub, val in parts:
        if isinstance(kind, tuple):  # unknown raw field
            wt = kind[1]
            if wt == 0:
                out += _key(f, 0) + _enc_varint(val)
            else:
                b = bytes.fromhex(val)
                out += _key(f, wt) + (_enc_varint(len(b)) if wt == 2 else b'') + b
        elif kind == 'm':
            b = encode(val, sub); out += _key(f, 2) + _enc_varint(len(b)) + b
        elif kind == 'rm':
            for x in val:
                b = encode(x, sub); out += _key(f, 2) + _enc_varint(len(b)) + b
        elif kind == 'pu':
            if val:
                b = b''.join(_enc_varint(int(x)) for x in val)
                out += _key(f, 2) + _enc_varint(len(b)) + b
        elif kind == 'map':
            kk, vk, vs = sub
            for k, v in val.items():
                kb = _enc_scalar(1, kk, int(k) if kk in ('u', 'i') else k)
                vb = (_key(2, 2) + _enc_varint(len(e := encode(v, vs))) + e) if vk == 'm' else _enc_scalar(2, vk, v)
                b = kb + vb
                out += _key(f, 2) + _enc_varint(len(b)) + b
        else:
            out += _enc_scalar(f, kind, val)
    return bytes(out)

# ---------------- schemas ----------------
ENHANCE = {1: ('Level', 'u', None), 2: ('Exp', 'u', None), 3: ('Break', 'u', None), 4: ('Evolue', 'u', None),
           5: ('Trust', 'u', None), 6: ('ProLevel', 'u', None), 11: ('Spines', 'pu', None), 12: ('Affixs', 'pu', None)}
ITEM = {1: ('Id', 'u', None), 2: ('Template', 'u', None), 3: ('Count', 'u', None), 4: ('Flag', 'u', None),
        5: ('Userdata', 'u', None), 6: ('Expiration', 'u', None), 7: ('Enhance', 'm', ENHANCE),
        8: ('Slots', 'map', ('u', 'u', None))}
LINEUP = {1: ('Index', 'u', None), 2: ('Name', 's', None), 3: ('Member1', 'u', None), 4: ('Member2', 'u', None),
          5: ('Member3', 'u', None)}
FRIEND_PIECES = {1: ('Index', 'u', None), 2: ('Pid', 'u', None), 3: ('Shape', 'u', None), 4: ('Expr', 'u', None),
                 5: ('Deleted', 'u', None)}
PLAYER_MAIL = {1: ('Mid', 'u', None), 2: ('Stat', 'u', None), 3: ('Time', 'u', None), 4: ('Expiration', 'u', None)}
PLAYER_ORDER = {1: ('TradeNo', 's', None), 2: ('Subchannel', 's', None), 3: ('DoneTime', 'u', None),
                4: ('RefundTime', 'u', None), 5: ('IsUnreal', 'u', None), 6: ('Supplement', 'u', None)}
PLAYER = {1: ('Pid', 'u', None), 2: ('Account', 's', None), 3: ('Provider', 's', None), 4: ('Channel', 's', None),
          5: ('Subchannel', 's', None), 11: ('Name', 's', None), 12: ('Sign', 's', None), 13: ('Sex', 'u', None),
          14: ('Level', 'u', None), 15: ('Exp', 'u', None), 16: ('Vigor', 'u', None),
          17: ('Money', 'map', ('s', 'i', None)), 18: ('Charged', 'u', None), 31: ('CreateTime', 'u', None),
          32: ('LastLoginTime', 'u', None), 33: ('LastVigorTime', 'u', None), 41: ('ItemIdAlloc', 'u', None),
          42: ('Items', 'rm', ITEM), 43: ('Solutions', 'rm', LINEUP), 44: ('Attrs', 'map', ('u', 'u', None)),
          45: ('StrAttrs', 'map', ('u', 's', None)), 46: ('ShowItems', 'pu', None), 47: ('ShowAttrs', 'pu', None),
          48: ('FriendPieces', 'map', ('u', 'm', FRIEND_PIECES)), 49: ('LastPieces', 'u', None),
          50: ('MailBox', 'map', ('u', 'm', PLAYER_MAIL)), 51: ('LastGlobalMailTime', 'u', None),
          52: ('LastPersonMid', 'u', None), 53: ('Badges', 'pu', None),
          60: ('OrderBox', 'map', ('s', 'm', PLAYER_ORDER)), 96: ('Tags', 'pu', None), 97: ('Serial', 'u', None),
          98: ('BanType', 'u', None), 99: ('BanExpr', 'u', None)}
RSP_LOGIN = {1: ('SessionId', 's', None), 2: ('Data', 'm', PLAYER), 3: ('NeedRename', 'u', None),
             4: ('AreaId', 'u', None), 5: ('TimeZone', 'i', None), 6: ('Timestamp', 'u', None),
             7: ('Certification', 'i', None), 8: ('GlobalAttrs', 'map', ('s', 'i', None)),
             9: ('WorldChannel', 'u', None), 10: ('GlobalStrAttrs', 'map', ('s', 's', None)),
             98: ('ErrorCode', 'u', None), 99: ('ErrorInfo', 's', None)}
REQ_RECONNECT = {1: ('Pid', 'u', None), 2: ('SessionId', 's', None), 3: ('WorldChannel', 'u', None), 4: ('Language', 's', None)}
RSP_RECONNECT = {1: ('SessionId', 's', None), 2: ('Data', 'm', PLAYER), 3: ('NeedRename', 'u', None), 4: ('TimeZone', 'i', None),
                 5: ('Timestamp', 'u', None), 6: ('WorldChannel', 'u', None)}
NTF_SYNC_PLAYER = {1: ('Sign', 's', None), 2: ('Core', 'map', ('u', 'u', None)), 3: ('Custom', 'map', ('u', 'u', None)),
                   4: ('CustomStr', 'map', ('u', 's', None)), 5: ('Items', 'rm', ITEM), 6: ('ShowItems', 'pu', None),
                   7: ('ShowAttrs', 'pu', None), 8: ('Money', 'map', ('s', 'i', None)),
                   9: ('Pieces', 'rm', FRIEND_PIECES), 10: ('Badges', 'pu', None), 11: ('Tags', 'pu', None)}
CALL = {1: ('Api', 's', None), 2: ('Param', 's', None), 3: ('Clicknum', 'u', None), 4: ('DependentParams', 's', None)}
NTF_CALL_SCRIPT = {1: ('Api', 's', None), 2: ('Arg', 's', None), 3: ('ExtraSync', 'm', NTF_SYNC_PLAYER)}
