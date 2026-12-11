"""Run every server test against one account file (each test works on its own temporary copy) and print a summary.
usage: python tests/run_all.py <account.json> [--smoke] [--login <login blob .bin> <messages.jsonl>]
  --smoke also runs test_event_smoke (every event's pak; takes a while).
  --login also runs test_login, test_pb_roundtrip, test_export and test_sdk_builtin (these two need mitmproxy installed) with a captured login.
Exit code 1 when any test fails.
"""
import os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
WITH_ACCOUNT = ['test_features', 'test_growth', 'test_quests', 'test_events', 'test_stages', 'test_shops', 'test_money',
                'test_items', 'test_lobby', 'test_equipment', 'test_activities', 'test_battlepass', 'test_gacha',
                'test_profiles', 'test_bosspvp', 'test_playerreturn', 'test_dlcrogue', 'test_element', 'test_house']

def run(name, args):
    t = time.time()
    r = subprocess.run([sys.executable, os.path.join(HERE, name + '.py')] + args, capture_output=True, text=True,
                       encoding='utf-8', errors='replace')
    out = (r.stdout + r.stderr).strip().splitlines()
    ok = r.returncode == 0 and not any(l.startswith('FAIL') for l in out)
    print(f'{"ok  " if ok else "FAIL"} {name:22} {time.time() - t:6.1f}s  {out[-1][:100] if out else ""}', flush=True)
    if not ok:
        for l in [l for l in out if l.startswith('FAIL') or 'Error' in l][:10]:
            print('      ' + l[:160])
    return ok

def main():
    a = sys.argv[1:]
    if not a or a[0].startswith('--'):
        sys.exit(__doc__)
    acc, fails = a[0], 0
    for name in WITH_ACCOUNT:
        if os.path.exists(os.path.join(HERE, name + '.py')):
            fails += not run(name, [acc])
    if '--smoke' in a:
        fails += not run('test_event_smoke', [acc])
    if '--login' in a:
        i = a.index('--login')
        blob, msgs = a[i + 1], a[i + 2]
        fails += not run('test_login', [blob, msgs])
        fails += not run('test_pb_roundtrip', [blob])
        fails += not run('test_export', [blob, msgs])
        fails += not run('test_sdk_builtin', [])
    print('ALL PASS' if not fails else f'{fails} FAILED')
    sys.exit(1 if fails else 0)

if __name__ == '__main__':
    main()
