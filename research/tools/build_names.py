"""Build item_names.json: "G,D,P,L" -> {name, table, i18n, extra} from extracted 3.6 Settings.

usage: python -I build_names.py <Settings dir> <out.json>
Tables are tab-separated: line 1 = type row (xxx_...), line 2 = column names, then rows.
I18n "file.key" resolves via all_language/**/<file>.txt (column en_US, fallback ja_JP, zh_CN).
"""
import glob, json, os, sys

S, out = sys.argv[1], sys.argv[2]

def table(path):
    rows = open(path, encoding='utf-8-sig', errors='replace').read().split('\n')
    if len(rows) < 2:
        return []
    cols = rows[1].rstrip('\r').split('\t')
    res = []
    for r in rows[2:]:
        r = r.rstrip('\r')
        if not r.strip():
            continue
        v = r.split('\t')
        res.append(dict(zip(cols, v)))
    return res

lang = {}
for p in glob.glob(os.path.join(S, 'all_language', '**', '*.txt'), recursive=True):
    stem = os.path.splitext(os.path.basename(p))[0].lower()
    d = lang.setdefault(stem, {})
    for row in table(p):
        k = row.get('Key')
        if k:
            d.setdefault(k, row.get('en_US') or row.get('ja_JP') or row.get('zh_CN') or '')

def tr(i18n, suffix=''):
    if not i18n or '.' not in i18n:
        return None
    f, k = i18n.split('.', 1)
    return lang.get(f.lower(), {}).get(k + suffix)

names = {}
for p in sorted(glob.glob(os.path.join(S, 'item', 'templates', '*.txt'))):
    tname = os.path.splitext(os.path.basename(p))[0]
    for row in table(p):
        try:
            key = ','.join(str(int(row[c])) for c in ('Genre', 'Detail', 'Particular', 'Level'))
        except (KeyError, ValueError):
            continue
        i18n = row.get('I18n', '')
        e = {'table': tname, 'i18n': i18n, 'name': tr(i18n) or i18n}
        for suf in ('_title', '_des', '_full'):
            t = tr(i18n, suf)
            if t and suf == '_title':
                e['title'] = t
        if row.get('Color'):
            e['rarity(color)'] = row['Color']
        names[key] = e

json.dump(names, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
from collections import Counter
print(len(names), 'templates;', Counter(v['table'] for v in names.values()).most_common())
missing = [k for k, v in names.items() if v['name'] == v['i18n']]
print('unresolved names:', len(missing), missing[:10])
