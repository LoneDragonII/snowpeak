"""Choose which account the offline game plays (takes effect at the next login).

usage: python tools/profiles.py                 list the accounts (* = chosen)
       python tools/profiles.py 12345678        play that account
       python tools/profiles.py --new "Name"    make a new account (created at its first login) and play it
       python tools/profiles.py --json          the list as JSON (for the launcher's window)
Saves are data/accounts/<id>.json; the choice is data/profile.json (snowpeak/profiles.py).
"""
import argparse, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from snowpeak import profiles

KIND = {'own': 'your account', 'local': 'offline account', 'new': 'new, not played yet'}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pid', nargs='?', type=int)
    ap.add_argument('--new', metavar='NAME')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    if a.new is not None:
        pid = profiles.new(a.new)
        print(f'new account {pid} chosen: it is created when you log in')
        return
    if a.pid:
        if a.pid not in {r['pid'] for r in profiles.profiles()}:
            sys.exit(f'no account {a.pid} (see: python tools/profiles.py)')
        profiles.select(a.pid)
        print(f'account {a.pid} chosen')
        return
    rows, cur = profiles.profiles(), profiles.selected()
    if a.json:
        sys.stdout.reconfigure(encoding='utf-8')
        print(json.dumps({'current': cur, 'profiles': [dict(r, kind_text=KIND[r['kind']]) for r in rows]}, ensure_ascii=False))
        return
    for r in rows:
        print(f'{"*" if r["pid"] == cur else " "} {r["pid"]:>10}  {r["name"]}  (level {r["level"]}, {KIND[r["kind"]]})')
    if not cur:
        print('\nno account chosen: the login screen decides')

if __name__ == '__main__':
    main()
