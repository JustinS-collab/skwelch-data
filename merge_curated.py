#!/usr/bin/env python3
"""After an edit to curated.json: lay it over the last published list without re-reading Discogs."""
import argparse, collections, json
from build_artists import PRESETS, normalise
ap = argparse.ArgumentParser()
ap.add_argument('--base'); ap.add_argument('--curated'); ap.add_argument('--out')
x = ap.parse_args()
try:
    base = json.load(open(x.base, encoding='utf-8'))
except FileNotFoundError:
    base = {'v': 'curated', 'a': {}}
cur = json.load(open(x.curated, encoding='utf-8'))
by = collections.defaultdict(list)
for p, names in cur.items():
    if p.startswith('_'):
        continue
    assert p in PRESETS, p
    for n in names:
        by[normalise(n)].append(p)
a = dict(base['a'])
for n, ps in by.items():
    ps = list(dict.fromkeys(ps))[:3]
    a[n] = ','.join(f'{p}:{100 // len(ps)}' for p in ps)
v = base['v'] if base['v'] != 'curated' else 'curated'
json.dump({'v': v, 'src': base.get('src', 'curated list'), 'n': len(a), 'a': dict(sorted(a.items()))},
          open(x.out, 'w', encoding='utf-8'), ensure_ascii=True, separators=(',', ':'))
print('merged', len(by), 'curated into', len(a))
