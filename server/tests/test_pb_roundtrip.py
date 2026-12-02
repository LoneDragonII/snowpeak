"""Round-trip test: decode a captured login blob with the schema, re-encode, decode again, compare.
usage: python -I tests/test_pb_roundtrip.py <login blob .bin>
"""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from snowpeak import pb

blob = open(sys.argv[1], 'rb').read()
a = pb.decode(blob, pb.RSP_LOGIN)
b2 = pb.encode(a, pb.RSP_LOGIN)
a2 = pb.decode(b2, pb.RSP_LOGIN)
same = json.dumps(a, sort_keys=True) == json.dumps(a2, sort_keys=True)
print('bytes in', len(blob), 'out', len(b2), 'identical bytes:', blob == b2, 'same after re-decode:', same)
unk = a.get('_unknown', []) + a['Data'].get('_unknown', [])
print('unknown fields:', [u[0] for u in unk])
d = a['Data']
print('player:', d['Name'], 'level', d.get('Level'), 'vigor', d.get('Vigor'), 'items', len(d['Items']),
      'attrs', len(d['Attrs']), 'strattrs', len(d.get('StrAttrs', {})), 'mails', len(d.get('MailBox', {})))
sys.exit(0 if same else 1)
