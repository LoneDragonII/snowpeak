"""Snowpeak local game server (port 5200) for the 3.6 client.

Framing (both directions): 39-byte header + body
  0  u16 BE  magic 0x011F
  2  u16 LE  opcode
  4  6       zero
  10 u32 LE  body length
  14 u32 LE  client: sequence; server: 2 when the body is zlib-compressed, else 0
  18 21      client: zero + 16-byte per-message hash (ignored); server: zero
Body: protobuf. op 7 ReqCallGS {1 Api, 2 Param(json)} -> op 8 RspCallGS + op 1010 NtfScript {1 Api, 2 Arg(json)}.
State changes are pushed with op 1004 NtfSyncPlayer, lineup changes with op 1005 NtfSyncLineup.
Opcode names follow MikuSB's CmdIds (MIT, https://github.com/MikuLeaks/MikuSB), used as a reference.

The account lives in data/accounts/<pid>.json (see snowpeak/account.py) and is saved after every change.
Accounts: --import <login blob .bin> imports a captured login; a local guest/mail login (sdk_addon.py) gets its own
new account on first game login (snowpeak/identity.py maps login uid -> account).
Calls without a handler get RspCallGS plus, if available, the NtfScript result captured from the live server
(data/replay.json, built by tools/build_replay.py from your own captures; optional). A handler that raises is logged
("handler error") and, with config reply_unknown_calls, answered with an empty reply, so the screen does not wait.

usage: python gameserver.py [--host 127.0.0.1] [--port 5200] [--import <blob.bin>] [--global KEY=VALUE ...]
"""
import argparse, asyncio, base64, glob, json, os, struct, time, zlib
from snowpeak import pb
from snowpeak import names
from snowpeak import growth_support
from snowpeak import battlepass, bosspvp, onlineboss, rewards, config, daily, events, features, gacha, identity, items, mall, profiles, quests, riki, shops, starter
from snowpeak.account import Account, Sync, new_login
from snowpeak.handlers import ERROR_REPLY, HANDLERS

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get('SNOWPEAK_DATA', os.path.join(HERE, 'data'))
HDR = 39
MAGIC = b'\x01\x1f'
OP_NAMES = {0: 'Heartbeat', 1: 'ReqLogin', 3: 'ReqReconnect', 7: 'ReqCallGS', 9: 'ReqUseItem', 11: 'ReqReadMail',
            13: 'ReqMailAttachment', 15: 'ReqDelMail', 25: 'ReqRecord', 51: 'ReqRankList', 53: 'ReqRank', 39: 'ReqPlayerRecommend',
            321: 'ReqChangeWorldChannel'}
OP_RSP_CALLGS, OP_NTF_SYNC, OP_NTF_LINEUP, OP_NTF_SCRIPT = 8, 1004, 1005, 1010
VIGOR_TICK = 30

def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)

def frame(op, body, compress=None):
    flag = 0
    if compress or (compress is None and len(body) > 60000):
        body = zlib.compress(body); flag = 2
    return MAGIC + struct.pack('<H', op) + b'\0' * 6 + struct.pack('<II', len(body), flag) + b'\0' * 21 + body

class Ctx:
    def __init__(self, account, session):
        self.account, self.session = account, session      # session: per-connection state (e.g. pending stage)
        self.sync, self.lineups, self.dirty = Sync(), [], False
        self.reply_api = None                               # NtfScript name if it differs from the call (False = none)
        self.scripts = []

class Conn:
    """Per-connection state: the logged-in account and session data (e.g. the stage being played)."""
    def __init__(self):
        self.account, self.session, self.new_player = None, {}, False

class Server:
    def __init__(self, global_attrs):
        self.global_attrs = global_attrs
        self.acc_dir = os.path.join(DATA, 'accounts')
        rp = os.path.join(DATA, 'replay.json')
        self.replay = json.load(open(rp)) if os.path.exists(rp) else {'login': [], 'rpc': {}, 'ops': {}}
        n = len(glob.glob(os.path.join(self.acc_dir, '*.json')))
        log(f'{n} saved account(s); {len(HANDLERS)} handlers, {len(self.replay["rpc"])} captured fallback results')

    def stored(self, m):
        return frame(m['op'], bytes.fromhex(m['body_hex']), compress=m['zlib'])

    async def handle(self, reader, writer):
        peer = writer.get_extra_info('peername')
        log('client connected', peer)
        conn = Conn()
        tick = asyncio.create_task(self._vigor_ticks(conn, writer))
        try:
            while True:
                hdr = await reader.readexactly(HDR)
                if hdr[:2] != MAGIC:
                    log('bad magic', hdr[:8].hex()); break
                op = struct.unpack_from('<H', hdr, 2)[0]
                ln = struct.unpack_from('<I', hdr, 10)[0]
                body = await reader.readexactly(ln) if ln else b''
                if body[:2] == b'\x78\x9c':
                    body = zlib.decompress(body)
                for pkt in self.dispatch(conn, op, body):
                    writer.write(pkt)
                await writer.drain()
        except asyncio.IncompleteReadError:
            pass
        except Exception as e:
            log('error', repr(e))
        finally:
            tick.cancel()
            log('client disconnected', peer)
            writer.close()

    async def _vigor_ticks(self, conn, writer):
        while True:
            await asyncio.sleep(VIGOR_TICK)
            if not conn.account:
                continue
            try:
                ctx = Ctx(conn.account, conn.session)
                if rewards.vigor_tick(ctx):
                    writer.write(frame(OP_NTF_SYNC, ctx.sync.encode()))
                    conn.account.save()
            except Exception as e:
                log('vigor tick error', repr(e))

    # ---------- accounts ----------
    def _files(self):
        return sorted(glob.glob(os.path.join(self.acc_dir, '*.json')), key=os.path.getmtime)

    def _template(self):
        files = self._files()
        return Account.load(files[0]).login if files else None

    def _unclaimed_export(self):
        """The newest account saved by Export-Account.bat (server/data/export/login_<time>_<pid>.bin) that no local
        login owns yet."""
        exp = os.path.join(os.path.dirname(self.acc_dir), 'export')
        if not os.path.isdir(exp):
            return None
        taken = identity.claimed_pids()
        for f in sorted(os.listdir(exp), reverse=True):
            pid = f.rsplit('_', 1)[-1].split('.')[0]
            if f.endswith('.bin') and pid.isdigit() and pid not in taken and os.path.exists(os.path.join(self.acc_dir, f'{pid}.json')):
                return int(pid)
        return None

    def pick_account(self, body):
        """ReqLogin {1 Provider, 2 Token (base64 JSON: authToken, uid, ...)} -> (Account, is_new)."""
        req = pb.decode(body, {1: ('Provider', 's', None), 2: ('Token', 's', None)})
        try:
            tok = json.loads(base64.b64decode(req.get('Token', '') + '=='))
        except Exception:
            tok = {}
        # the account chosen in the launcher window wins over whatever the login screen sent
        chosen = profiles.selected()
        if chosen:
            path = profiles.path(chosen)
            if os.path.exists(path):
                return Account.load(path), False
            name = profiles.take_pending(chosen) or f'Adjutant{chosen % 10000:04d}'
            acc = Account(path, new_login(chosen, f'{names.get("channel")}__p{chosen}', name, self._template()))
            acc.save()
            log(f'created new profile {chosen} ({name})')
            return acc, True
        local = identity.by_token(tok.get('authToken'))
        if local:
            if not local.get('pid'):
                # first login of this local account: take over an account saved with Export-Account.bat, if any
                exported = self._unclaimed_export()
                if exported:
                    identity.set_pid(local['uid'], exported)
                    log(f'local login {local["uid"]} ({local["kind"]}) -> exported account {exported}')
                    return Account.load(os.path.join(self.acc_dir, f'{exported}.json')), False
            pid = local.get('pid') or local['uid']
            path = os.path.join(self.acc_dir, f'{pid}.json')
            if os.path.exists(path):
                return Account.load(path), False
            acc = Account(path, new_login(pid, f'{names.get("channel")}__{local["uid"]}', local['nickname'], self._template()))
            acc.save(); identity.set_pid(local['uid'], pid)
            log(f'created new account {pid} for local login {local["uid"]} ({local["kind"]})')
            return acc, True
        # a real official token: the account imported from that player's captured login
        want = f'{names.get("channel")}__{tok.get("uid", "")}'
        for f in reversed(self._files()):
            acc = Account.load(f)
            if acc.p.get('Account') == want:
                return acc, False
        files = self._files()
        return (Account.load(files[-1]), False) if files else (None, False)

    def login(self, conn, body):
        conn.account, conn.new_player = self.pick_account(body)
        if not conn.account:
            log('ReqLogin: no account available (import one with --import, or log in as guest)')
            return []
        if conn.account.repaired:
            log(f'repaired {conn.account.repaired} item flag(s)')
        if starter.due(conn.account):                    # prologue done before starters were given
            starter.give(Ctx(conn.account, conn.session)); conn.account.save()
            log('gave the starting characters')
        p = conn.account.p
        log(f'ReqLogin -> {p.get("Name")} (pid {p.get("Pid")}, {len(p["Items"])} items)' + (' [new player]' if conn.new_player else ''))
        lctx = Ctx(conn.account, conn.session)                  # quests: day/week resets, login day, untracked done
        quests.on_login(lctx); shops.restock(lctx); features.on_login(lctx)
        gacha.exchange_refresh(lctx)
        talents = growth_support.fill_all(lctx)
        if talents:
            log(f'logistics talents rolled for {talents} card(s) that had none')
        opened = mall.open_auto_boxes(lctx)
        if opened:
            log(f'bundle boxes left in the bag opened (a [0, n] entry = Premium refunded for an outfit bought twice): {opened}')
            lctx.dirty = True
        if riki.repair(conn.account):
            log('archive entries moved to their real place (once per save)')
            lctx.dirty = True
        if riki.backfill(conn.account):
            lctx.dirty = True
        if lctx.dirty:
            conn.account.save()
        got = daily.login_reward(conn.account)
        if got:
            log(f'daily login reward: {got} Money')
            battlepass.add_exp(Ctx(conn.account, conn.session), config.get('bp_exp_daily_login'))
            conn.account.save()
        pushes = events.on_login(conn.account, log)          # sets the (virtual) clock before the login timestamp
        unlocked = gacha.on_login(conn.account)
        if unlocked:
            log(f'gacha: pick-up choice unlocked on banner(s) {unlocked}')
        rewards.vigor(Ctx(conn.account, conn.session))
        out = [frame(2, conn.account.encode_login(self.global_attrs), compress=True)]
        conn.account.save()
        # captured login pushes (world chat url, settings, event times...). Friend lists (0x3f8, 0x3fb) belong to
        # the captured player, so only the imported account gets them.
        skip = {2} | ({0x3f8, 0x3fb} if conn.new_player or not p.get('Account', '').startswith(names.get('channel') + '__1') else set())
        out += [self.stored(m) for m in self.replay['login'] if m['op'] not in skip and not self.replaced_push(m)]
        pushes.append(('FunctionRouter_CheckLoginBg', {'nID': 2}))   # login background: the art pak's rotating entry
        pushes.append(('NtfWorldChatHostUrl', {'HostUrl': 'https://snowpeak-chat.invalid/chat/'}))
        pushes.append(('SettingControl', {'Account': 0, 'GiftCode': 0, 'GiftCodeParam1': '-', 'GiftCodeParam2': '',
                                          'LANGUAGE': config.get('language') or 'en_US', 'Questionnaire': 0, 'Rename': 0}))
        pushes.append(('DefendLogic_CheckOpenAct', {'bOpen': False, 'nEndTime': 0, 'nId': 0, 'nBeginTime': 0}))
        pushes.append(('IBLogic_ChangeLimit', {'nLimit': 0}))
        for api, arg in pushes:
            out.append(frame(OP_NTF_SCRIPT, pb.encode({'Api': api, 'Arg': json.dumps(arg, separators=(',', ':'))}, pb.NTF_CALL_SCRIPT)))
        return out

    REPLACED_PUSHES = {'DLC_SyncTime', 'FunctionRouter_CheckLoginBg', 'NtfWorldChatHostUrl', 'SettingControl',
                       'DefendLogic_CheckOpenAct', 'IBLogic_ChangeLimit'}     # captured login pushes the server now generates itself

    def replaced_push(self, m):
        if m['op'] != OP_NTF_SCRIPT:
            return False
        body = bytes.fromhex(m['body_hex'])
        return pb.decode(body, pb.NTF_CALL_SCRIPT).get('Api') in self.REPLACED_PUSHES      # stored uncompressed

    def call(self, conn, body):
        req = pb.decode(body, pb.CALL)
        api, param = req.get('Api', '?'), req.get('Param', '')
        try:
            args = json.loads(param) if param else None
        except ValueError:
            args = param
        out = [frame(OP_RSP_CALLGS, b'')]
        h = HANDLERS.get(api)
        if h and conn.account:
            ctx = Ctx(conn.account, conn.session)
            try:
                result = h(ctx, {} if args is None else args)
                if isinstance(args, dict):
                    sub = args.get('tbParam') if isinstance(args.get('tbParam'), dict) else {}
                    riki.on_monsters(conn.account, args.get('tbMonster') or sub.get('tbMonster'))
                riki.flush(ctx)
            except Exception as e:
                log(f'CallGS {api} handler error: {e!r}  args={param[:200]}')
                if config.get('reply_unknown_calls') and ctx.reply_api is not False:
                    fix = ERROR_REPLY.get(api)
                    arg = json.dumps(fix(args) if fix else {}, separators=(',', ':'))
                    out.append(frame(OP_NTF_SCRIPT, pb.encode({'Api': ctx.reply_api or api, 'Arg': arg}, pb.NTF_CALL_SCRIPT)))
                return out
            if not ctx.sync.empty():
                out.append(frame(OP_NTF_SYNC, ctx.sync.encode()))
            for lu in ctx.lineups:
                out.append(frame(OP_NTF_LINEUP, pb.encode({'Lineup': lu}, {1: ('Lineup', 'm', pb.LINEUP)})))
            arg = '' if result is None else (result if isinstance(result, str) else json.dumps(result, separators=(',', ':')))
            if ctx.reply_api is not False:
                out.append(frame(OP_NTF_SCRIPT, pb.encode({'Api': ctx.reply_api or api, 'Arg': arg}, pb.NTF_CALL_SCRIPT)))
            for extra_api, extra in ctx.scripts:
                out.append(frame(OP_NTF_SCRIPT, pb.encode({'Api': extra_api, 'Arg': json.dumps(extra, separators=(',', ':'))}, pb.NTF_CALL_SCRIPT)))
            if ctx.dirty:
                conn.account.save()
            log(f'CallGS {api} {param[:120]} -> handled' + (' (saved)' if ctx.dirty else ''))
            return out
        res = self.replay['rpc'].get(api)
        if res:
            log(f'CallGS {api} {param[:120]} -> captured result')
            out.append(frame(OP_NTF_SCRIPT, bytes.fromhex(res)))
        elif config.get('reply_unknown_calls') and conn.account:
            # no handler yet: an empty reply under the same name, so the screen stops waiting (features.py)
            log(f'CallGS {api} {param[:120]} -> [no handler, empty reply]')
            out.append(frame(OP_NTF_SCRIPT, pb.encode({'Api': api, 'Arg': '{}'}, pb.NTF_CALL_SCRIPT)))
        else:
            log(f'CallGS {api} {param[:120]} -> [no handler]')
        return out

    def use_item(self, conn, body):
        req = pb.decode(body, items.REQ_USE_ITEM)
        if not conn.account:
            return [frame(10, b'')]
        ctx = Ctx(conn.account, conn.session)
        try:
            api, result, note = items.use_item(ctx, req.get('Id', 0), req.get('Count', 1))
            riki.flush(ctx)
        except Exception as e:
            log(f'ReqUseItem handler error: {e!r}  req={req}')
            api, result, note = 'Item_OpenBox', {'tbAward': []}, 'error'
        out = []
        if not ctx.sync.empty():
            out.append(frame(OP_NTF_SYNC, ctx.sync.encode()))
        out.append(frame(OP_NTF_SCRIPT, pb.encode({'Api': api, 'Arg': json.dumps(result, separators=(',', ':'))}, pb.NTF_CALL_SCRIPT)))
        out.append(frame(10, b''))
        if ctx.dirty:
            conn.account.save()
        log(f'ReqUseItem {note}' + (' (saved)' if ctx.dirty else ''))
        return out

    def rename(self, conn, body):
        """ReqRename (op 5) {1 Name}: the new player's name screen (UMG/Bename) and later renames. Empty RspRename
        (op 6) = success (client Event.Rename(0)); attr 99/6 counts renames (the client skips naming when > 0)."""
        name = (pb.decode(body, {1: ('Name', 's', None)}).get('Name') or '').strip()
        out = []
        if conn.account and name:
            acc = conn.account
            acc.p['Name'] = name[:20]
            sync = Sync()
            n = acc.get_attr(99, 6) + 1
            acc.set_attr(99, 6, n); sync.attr(99, 6, n)
            acc.save()
            out.append(frame(OP_NTF_SYNC, sync.encode()))
            log(f'ReqRename -> {name!r} (rename {n})')
        out.append(frame(6, b''))
        return out

    def reconnect(self, conn, body):
        """ReqReconnect {Pid, SessionId}: the same player again after a dropped connection; RspReconnect (op 4) carries the
        current save (before 2026-10-28 this was answered with the recorded login of 2026-10-13)."""
        req = pb.decode(body, pb.REQ_RECONNECT)
        path = os.path.join(self.acc_dir, f"{int(req.get('Pid') or 0)}.json")
        if not os.path.exists(path):
            log(f'ReqReconnect for unknown pid {req.get("Pid")}')
            return [frame(4, pb.encode({'SessionId': ''}, pb.RSP_RECONNECT))]
        conn.account = Account.load(path)
        log(f'ReqReconnect -> pid {req.get("Pid")}')
        rewards.vigor(Ctx(conn.account, conn.session))
        out = [frame(4, conn.account.encode_reconnect(), compress=True)]
        conn.account.save()
        return out

    def client_attr(self, conn, op, body):
        """NtfSetAttr (1011) {1 Gid, 2 Sid, 3 Val} / NtfSetStrAttr (1012, Val a string): values the client stores in
        the account itself (tutorial steps, settings, seen flags...). Saved; no reply (MikuSB HandlerNtfSetAttr)."""
        req = pb.decode(body, {1: ('Gid', 'u', None), 2: ('Sid', 'u', None), 3: ('Val', 's' if op == 1012 else 'u', None)})
        if conn.account and req.get('Gid') is not None:
            g, s, v = req['Gid'], req.get('Sid', 0), req.get('Val', '' if op == 1012 else 0)
            if op == 1012:
                conn.account.set_str_attr(g, s, v)
            else:
                conn.account.set_attr(g, s, v)
            conn.account.save()
        return []

    def read_items(self, conn, body):
        """NtfReadItem (1015) {1 item ids}: items the client has shown (new outfits, profile pictures, weapon skins...).
        Their read flag (4) is saved, so the "new" marks do not come back at the next login. No reply."""
        ids = pb.decode(body, {1: ('Ids', 'pu', None)}).get('Ids') or []
        n = 0
        for iid in ids if conn.account else []:
            it = conn.account.item(int(iid))
            if it and not int(it.get('Flag') or 0) & 4:
                it['Flag'] = int(it.get('Flag') or 0) | 4; n += 1
        if n:
            conn.account.save()
        return []

    def mail(self, conn, op, body):
        """ReqReadMail (11) / ReqMailAttachment (13) / ReqDelMail (15) {1 mail id}: answered like the captured official
        replies, RspReadMail (12) and RspMailAttachment (14) {1 the same id}, RspDelMail (16) empty. Player.MailBox
        keeps the state (Stat bit 1 read, bit 2 attachment taken); a deleted mail leaves it."""
        mid = int(pb.decode(body, {1: ('Mid', 'u', None)}).get('Mid') or 0)
        box = conn.account.p.setdefault('MailBox', {})
        m = box.get(str(mid)) or box.get(mid)
        log(f'{OP_NAMES.get(op, op)} mail {mid}' + ('' if m else ' (not in the mailbox)'))
        if op == 15:
            box.pop(str(mid), None); box.pop(mid, None)
            conn.account.save()
            return [frame(16, b'')]
        if m:
            m['Stat'] = int(m.get('Stat') or 0) | (1 if op == 11 else 3)
            conn.account.save()
        return [frame(op + 1, pb.encode({'Mid': mid}, {1: ('Mid', 'u', None)}))]

    def dispatch(self, conn, op, body):
        if op == 0:
            return []
        if op == 1:
            return self.login(conn, body)
        if op == 7:
            return self.call(conn, body)
        if op == 9:
            return self.use_item(conn, body)
        if op == 5:
            return self.rename(conn, body)
        if op == 3:
            return self.reconnect(conn, body)
        if op in (1011, 1012):
            return self.client_attr(conn, op, body)
        if op == 0x3f7:
            return self.read_items(conn, body)
        if op in (11, 13, 15) and conn.account:
            return self.mail(conn, op, body)
        if op in (51, 53) and conn.account:              # ReqRankList / ReqRank: offline the player ranks alone
            name = pb.decode(body, {1: ('n', 's', None)}).get('n', '')
            score = (bosspvp.rank_score(conn.account) if name.startswith('BossChallenge_Rank') else
                     onlineboss.rank_score(conn.account) if name.startswith('OnlineBossCoop_Rank') else 0)
            pid = str(conn.account.p.get('Pid', ''))
            if op == 51:
                item = {1: ('MemberName', 's', None), 2: ('Score', 'u', None), 3: ('Info', 's', None)}
                rows = [{'MemberName': pid, 'Score': score, 'Info': '0'}] if score else []
                return [frame(52, pb.encode({'RankName': name, 'List': rows}, {1: ('RankName', 's', None), 2: ('List', 'rm', item)}))]
            info = {'Score': score, 'Rank': 1 if score else 0, 'Sum': 1 if score else 0, 'Info': ''}
            return [frame(54, pb.encode(info, {1: ('Score', 'u', None), 2: ('Rank', 'u', None), 3: ('Sum', 'u', None), 4: ('Info', 's', None)}))]
        if op == 25 and conn.account:                    # ReqRecord "GACHA_<banner>": the offline pull history
            key = pb.decode(body, {1: ('n', 's', None)}).get('n', '')
            if key.startswith('GACHA_'):
                body = b''.join(bytes([10]) + pb._enc_varint(len(r.encode())) + r.encode() for r in gacha.records(conn.account, key))
                return [frame(26, body)]
        key = str(op) + (':' + (pb.decode(body, {1: ('n', 's', None)}).get('n', '')) if op == 25 else '')
        resp = self.replay['ops'].get(key)
        log(f'{OP_NAMES.get(op, hex(op))} ({len(body)} bytes)' + ('' if resp else '   [unhandled]'))
        return [self.stored(m) for m in resp] if resp else []

async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=5200)
    ap.add_argument('--import', dest='imp', help='import a captured login blob (.bin) as an account, then serve')
    ap.add_argument('--global', dest='glob', nargs='*', default=[],
                    help='server switches sent at login, e.g. SKIN_AMEND_SWITCH=1')
    a = ap.parse_args()
    if a.imp:
        acc = Account.import_blob(a.imp, os.path.join(DATA, 'accounts'))
        log(f'imported {a.imp} -> {acc.path}')
    ga = {}
    if config.get('uncensor'):
        # the game's own censorship switches (client Resource/ResourceAmend.lua): SKIN_AMEND_SWITCH > 0 swaps
        # pictures, spines, scenes, movies and voices for their censored versions; LOCALIZATION_TIME_* hides
        # content from accounts created after a date. The official server sent them on; offline they are off.
        ga.update(SKIN_AMEND_SWITCH=0, LOCALIZATION_TIME_SWITCH=0, LOCALIZATION_TIME_OVER_SWITCH=0)
    ga.update({k: int(v) for k, v in (x.split('=', 1) for x in a.glob)})
    if ga:
        log('server switches: ' + ', '.join(f'{k}={v}' for k, v in ga.items()))
    s = Server(ga)
    srv = await asyncio.start_server(s.handle, a.host, a.port)
    log(f'game server listening on {a.host}:{a.port} (data: {os.path.abspath(DATA)})')
    async with srv:
        await srv.serve_forever()

if __name__ == '__main__':
    asyncio.run(main())
