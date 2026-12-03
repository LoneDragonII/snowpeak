"""Persistent account store.

An account file (data/accounts/<pid>.json) holds the decoded RspLogin message (schema pb.RSP_LOGIN):
{"login": {...RspLogin..., "Data": {...Player...}}}. It is re-encoded on every login, so whatever the
handlers change is what the client gets next time. Server-only Player keys (e.g. GachaRecords, the recruitment
history) are kept in the file but left out of the login message (wire_player). Writes are atomic (temp file + replace).
"""
import json, os, time, uuid
from . import clock, names, pb

def pack_gdpl(g, d, p, l):
    return l << 48 | p << 32 | d << 16 | g

def unpack_gdpl(t):
    return (t & 0xffff, (t >> 16) & 0xffff, (t >> 32) & 0xffff, t >> 48)

PLAYER_SCHEMA = next(s[2] for s in pb.RSP_LOGIN.values() if s[0] == 'Data')

def attr_key(gid, sid):
    return gid << 16 | sid

class Account:
    def __init__(self, path, login):
        self.path = path
        self.login = login
        self.p = login['Data']
        self.p.setdefault('Items', [])
        self.p.setdefault('Attrs', {})
        self.attr_changes = []
        self._index()
        self.repaired = self.normalize_use_flags()

    def normalize_use_flags(self):
        """Weapons (G2) and logistics (G3) carry FLAG_USE exactly when a character has them equipped
        (true for every item in the official saves). Repairs saves touched by older server versions."""
        equipped = set()
        for c in self.p['Items']:
            if (c['Template'] & 0xffff) == 1:
                for k, v in c.get('Slots', {}).items():
                    if int(k) in (1, 2, 3, 4, 8, 9, 10, 11, 12, 13) and v:
                        equipped.add(int(v))
        fixed = 0
        for it in self.p['Items']:
            if (it['Template'] & 0xffff) in (2, 3):
                f = int(it.get('Flag', 0)); nf = f | 1 if it['Id'] in equipped else f & ~1
                if nf != f:
                    it['Flag'] = nf; fixed += 1
        return fixed

    # ---------- persistence ----------
    @classmethod
    def load(cls, path):
        return cls(path, json.load(open(path, encoding='utf-8'))['login'])

    @classmethod
    def import_blob(cls, blob_path, accounts_dir):
        login = pb.decode(open(blob_path, 'rb').read(), pb.RSP_LOGIN)
        pid = login['Data']['Pid']
        acc = cls(os.path.join(accounts_dir, f'{pid}.json'), login)
        acc.save()
        return acc

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump({'login': self.login}, f, ensure_ascii=False)
        os.replace(tmp, self.path)

    # ---------- login ----------
    def wire_player(self):
        known = {s[0] for s in PLAYER_SCHEMA.values()} | {'_unknown'}
        return {k: v for k, v in self.p.items() if k in known}

    def encode_login(self, global_attrs=None):
        now = clock.now()
        self.login['SessionId'] = str(uuid.uuid4())
        self.login['Timestamp'] = now
        self.login['TimeZone'] = clock.ZONE_HOURS
        self.p['LastLoginTime'] = now
        if global_attrs:
            self.login.setdefault('GlobalAttrs', {}).update(global_attrs)
        return pb.encode(dict(self.login, Data=self.wire_player()), pb.RSP_LOGIN)

    def encode_reconnect(self):
        now = clock.now()
        self.login['SessionId'] = str(uuid.uuid4())
        self.p['LastLoginTime'] = now
        msg = {'SessionId': self.login['SessionId'], 'Data': self.wire_player(), 'TimeZone': clock.ZONE_HOURS, 'Timestamp': now}
        if self.login.get('WorldChannel') is not None:
            msg['WorldChannel'] = self.login['WorldChannel']
        return pb.encode(msg, pb.RSP_RECONNECT)

    # ---------- items ----------
    def _index(self):
        self.items = {it['Id']: it for it in self.p['Items']}

    def item(self, iid):
        return self.items.get(int(iid))

    def new_item_id(self):
        self.p['ItemIdAlloc'] = max(self.p.get('ItemIdAlloc', 0), max(self.items, default=0)) + 1
        return self.p['ItemIdAlloc']

    def add_item(self, g, d, p, l, count=1, enhance=None, slots=None):
        it = {'Id': self.new_item_id(), 'Template': pack_gdpl(g, d, p, l), 'Count': count, 'Flag': 0,
              'Userdata': clock.now()}
        if enhance:
            it['Enhance'] = enhance
        if slots:
            it['Slots'] = {str(k): v for k, v in slots.items()}
        self.p['Items'].append(it)
        self.items[it['Id']] = it
        from . import riki
        riki.on_item(self, it['Template'])
        return it

    def find_stack(self, g, d, p, l):
        t = pack_gdpl(g, d, p, l)
        return next((it for it in self.p['Items'] if it['Template'] == t), None)

    def set_slot(self, it, slot, value):
        it.setdefault('Slots', {})[str(slot)] = int(value)

    def slot(self, it, slot):
        return int(it.get('Slots', {}).get(str(slot), 0))

    # ---------- attributes ----------
    def get_attr(self, gid, sid):
        return int(self.p['Attrs'].get(str(attr_key(gid, sid)), 0))

    def set_attr(self, gid, sid, val):
        self.p['Attrs'][str(attr_key(gid, sid))] = int(val)

    # ---------- Premium (premium currency, money type 1) ----------
    # The client reads it with me:GetMoney("<Channel>.<Subchannel>") (Cash.lua Cash.HasMoney), i.e. the Player.Money
    # map, NOT an attribute. Official saves have e.g. {"pc_<channel>.pc_<channel>": 10}.
    def money_key(self):
        pc = 'pc_' + names.get('channel')
        return f"{self.p.get('Channel') or pc}.{self.p.get('Subchannel') or pc}"

    def premium(self):
        return int(self.p.setdefault('Money', {}).get(self.money_key(), 0))

    def set_premium(self, n):
        self.p.setdefault('Money', {})[self.money_key()] = int(n)

    def get_str_attr(self, gid, sid):
        return self.p.setdefault('StrAttrs', {}).get(str(attr_key(gid, sid)), '')

    def set_str_attr(self, gid, sid, val):
        self.p.setdefault('StrAttrs', {})[str(attr_key(gid, sid))] = val

    # ---------- lineups ----------
    def set_lineup(self, index, name, m1, m2, m3):
        sol = self.p.setdefault('Solutions', [])
        lu = next((x for x in sol if x.get('Index') == index), None)
        if lu is None:
            lu = {'Index': index}; sol.append(lu)
        lu.update({'Name': name or '', 'Member1': m1, 'Member2': m2, 'Member3': m3})
        for k in ('Name', 'Member1', 'Member2', 'Member3'):
            if not lu[k]:
                lu.pop(k)
        return lu

class Sync:
    """Collects changes for one NtfSyncPlayer (op 1004)."""
    def __init__(self):
        self.items, self.custom, self.core, self.custom_str, self.money = {}, {}, {}, {}, {}
        self.show_items = self.show_attrs = None

    def item(self, it):
        self.items[it['Id']] = it

    def attr(self, gid, sid, val):
        self.custom[str(attr_key(gid, sid))] = int(val)

    def str_attr(self, gid, sid, val):
        self.custom_str[str(attr_key(gid, sid))] = val

    def empty(self):
        return not (self.items or self.custom or self.core or self.custom_str or self.money or self.show_items is not None
                    or self.show_attrs is not None)

    def encode(self):
        msg = {}
        if self.core:
            msg['Core'] = self.core
        if self.custom:
            msg['Custom'] = self.custom
        if self.custom_str:
            msg['CustomStr'] = self.custom_str
        if self.money:
            msg['Money'] = self.money
        if self.items:
            msg['Items'] = list(self.items.values())
        if self.show_items is not None:
            msg['ShowItems'] = list(self.show_items)
        if self.show_attrs is not None:
            msg['ShowAttrs'] = list(self.show_attrs)
        return pb.encode(msg, pb.NTF_SYNC_PLAYER)

def new_login(pid, account, name, template=None):
    """A fresh RspLogin for a brand-new player. Top-level fields (area, time zone, server switches) are copied
    from `template` (an existing decoded login) when given. The client runs its own new-player flow."""
    now = clock.now()
    login = {k: v for k, v in (template or {}).items() if k not in ('Data', 'SessionId', 'Timestamp', 'NeedRename')}
    login.setdefault('AreaId', 245)
    login.setdefault('TimeZone', 8)
    login['Data'] = {'Pid': pid, 'Account': account, 'Provider': names.get('provider'), 'Channel': 'pc_' + names.get('channel'),
                     'Subchannel': 'pc_' + names.get('channel'),
                     'Name': name, 'Level': 1, 'Exp': 0, 'Vigor': 240, 'CreateTime': now, 'LastLoginTime': now,
                     'LastVigorTime': now, 'ItemIdAlloc': 0, 'Items': [], 'Attrs': {}}
    return login
