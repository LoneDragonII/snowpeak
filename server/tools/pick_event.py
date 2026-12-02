"""Choose which past event is live in the offline game (takes effect at the next login).

usage: python tools/pick_event.py             list the events and the current choice
       python tools/pick_event.py 28          make event 28 live (the server runs at a date inside its original period)
       python tools/pick_event.py 28 --date "2025-06-20 12:00"   pick the exact virtual date yourself
       python tools/pick_event.py off         no event: real time
       python tools/pick_event.py --json      the list as JSON (for the launcher's event window)
Names come from your own extracted language tables.
"""
import argparse, json, os, re, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from snowpeak import events, gamedata

def _lang(rel):
    try:
        return {r.get('Key'): r.get('en_US') for r in gamedata.table(rel)}
    except Exception:
        return {}

def names():
    ui, chapter = _lang('all_language/ui/ui'), _lang('all_language/ui/chapter')
    ui.update({k: v for k, v in _lang('all_language/ui/activity').items() if str(k).startswith('FormerDlc')})
    out = {}
    for eid, row in events.events().items():
        uc = str(row.get('UnlockChapter') or '').strip()
        out[eid] = (ui.get(f'TxtDLC{eid}Name') or (chapter.get(f'main_{uc}') if uc else None)
                    or ui.get(f'TxtDLC{eid}.BtnStory')
                    or (ui.get(f'FormerDlc{eid}_title') or '').replace(' (Rerun)', '') or f'Event {eid}')
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('event', nargs='?')
    ap.add_argument('--date')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    evs, nm = events.events(), names()
    fill = lambda s: re.sub(r'\{(\d+)\}', lambda m: '"%s"' % nm.get(int(m.group(1)), 'event ' + m.group(1)), s)
    if a.json:
        cur, _ = events.selection()
        day = lambda s: time.strftime('%Y-%m-%d', time.localtime(s))
        out = [{'id': eid, 'name': nm[eid], 'start': day(events.times(r)['nStartTime']), 'end': day(events.times(r)['nEndTime']),
                'note': fill(events.no_hub().get(eid, (None, ''))[1] or events.RERUN_NOTE.get(eid, '')),
                'playable': events.no_hub().get(eid, (eid,))[0] is not None}
               for eid, r in sorted(evs.items())]
        sys.stdout.reconfigure(encoding='utf-8')
        print(json.dumps({'current': cur, 'events': out}, ensure_ascii=False))
        return
    if a.event is None:
        cur, date = events.selection()
        for eid, row in sorted(evs.items()):
            t = events.times(row)
            mark = '*' if eid == cur else ' '
            note = f'  ({fill(events.NO_HUB[eid][1])})' if eid in events.no_hub() else (f'  ({fill(events.RERUN_NOTE[eid])})' if eid in events.RERUN_NOTE else '')
            print(f'{mark} {eid:>3}  {time.strftime("%Y-%m-%d", time.localtime(t["nStartTime"]))} .. '
                  f'{time.strftime("%Y-%m-%d", time.localtime(t["nEndTime"]))}  {nm[eid]}{note}')
        print(f'\ncurrent: {cur or "none (real time)"}' + (f', date {date}' if date else ''))
        return
    if a.event.lower() in ('off', 'none', '0'):
        events.select(None)
        print('no event: the server uses real time from the next login')
        return
    eid = int(a.event)
    if eid not in evs:
        sys.exit(f'no event {eid}; run without arguments to list them')
    try:
        events.select(eid, a.date)
    except ValueError as e:
        sys.exit(f'event {eid} "{nm[eid]}" cannot be opened: {e}')
    if eid in events.no_hub():
        eid = events.NO_HUB[eid][0]
        print(f'(runs as event {eid} "{nm[eid]}")')
    v = events.virtual_date(evs[eid], a.date)
    print(f'event {eid} "{nm[eid]}" selected: the game will run at {time.strftime("%Y-%m-%d %H:%M", time.localtime(v))} '
          f'from the next login (log out to the title screen and back in, or restart the game)')

if __name__ == '__main__':
    main()
