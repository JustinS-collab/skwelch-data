#!/usr/bin/env python3
"""The same checks the app runs before it trusts a downloaded list. Fails the build if they don't pass."""
import json, re, sys
from build_artists import PRESETS
p = sys.argv[1]
raw = open(p, 'rb').read()
assert len(raw) <= 8 * 1024 * 1024, 'too big'
d = json.loads(raw)
assert isinstance(d.get('v'), str) and 0 < len(d['v']) <= 40, 'bad version'
a = d.get('a')
assert isinstance(a, dict) and 1000 <= len(a) <= 200000, f'odd artist count: {len(a) if isinstance(a, dict) else a}'
val = re.compile(r'^[a-z]+:\d{1,3}(,[a-z]+:\d{1,3}){0,2}$')
bad = 0
for k, v in a.items():
    ok = isinstance(k, str) and 0 < len(k) <= 80 and re.fullmatch(r'[a-z0-9 ]+', k) and isinstance(v, str) and val.match(v) \
        and all(x.split(':')[0] in PRESETS and 1 <= int(x.split(':')[1]) <= 100 for x in v.split(','))
    bad += not ok
assert bad <= len(a) * 0.01, f'{bad} bad entries'
print(f'OK: {len(a):,} artists, version {d["v"]}, {len(raw) / 1e6:.1f} MB')
