"""TESTING TOOL: add currency to an offline account so purchases can be tried without grinding.

Disabled unless server/config.json has "dev_grants_enabled": true (or --i-know is passed).
Run it while the game server is stopped. It backs up the save first (<pid>.json.bak-<timestamp>).

usage: python tools/dev_grant.py --pid <account id> [--money N] [--gold N] [--silver N] [--i-know]
  money  = Premium (mall outfits cost 48/68/128), gold = Gold, silver = Silver
"""
import argparse, os, shutil, socket, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from snowpeak import config
from snowpeak.account import Account

SIDS = {'money': None, 'gold': 5, 'silver': 7}   # gold/silver: attribute group 1, sid = type*2+1; money: Player.Money
DATA = os.environ.get('SNOWPEAK_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))

ap = argparse.ArgumentParser()
ap.add_argument('--pid', required=True)
for k in SIDS:
    ap.add_argument(f'--{k}', type=int, default=0)
ap.add_argument('--i-know', action='store_true', help='allow even if dev_grants_enabled is false')
ap.add_argument('--port', type=int, default=5200)
a = ap.parse_args()

if not (config.get('dev_grants_enabled') or a.i_know):
    sys.exit('dev grants are disabled (set "dev_grants_enabled": true in server/config.json, or pass --i-know)')
s = socket.socket()
if s.connect_ex(('127.0.0.1', a.port)) == 0:
    sys.exit(f'the game server is running on port {a.port}: stop it first, or it will overwrite this change')
s.close()

path = os.path.join(DATA, 'accounts', f'{a.pid}.json')
if not os.path.exists(path):
    sys.exit(f'no account file {path}')
backup = f'{path}.bak-{time.strftime("%Y%m%d-%H%M%S")}'
shutil.copy2(path, backup)
acc = Account.load(path)
for k, sid in SIDS.items():
    n = getattr(a, k)
    if not n:
        continue
    if sid is None:
        before = acc.premium(); acc.set_premium(before + n)
    else:
        before = acc.get_attr(1, sid); acc.set_attr(1, sid, before + n)
    print(f'{k}: {before} -> {before + n}')
acc.save()
print(f'saved {path} (backup: {backup})')
