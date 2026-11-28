#!/usr/bin/env python3
"""
Builds artists.json from Wikidata (CC0): artists and the genres listed for them (property P136),
mapped onto Skwelch's presets, with curated.json laid on top (it wins).

Wikidata's query service asks bots to identify themselves honestly and to go easy on it: one query at
a time, a pause between queries, and backing off when told to (HTTP 429). This does all three.

Usage: python wikidata_artists.py --curated curated.json --out artists.json [--label 2026-12-04]
"""
import argparse
import collections
import gzip
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from build_artists import PRESETS, encode, normalise, SKIP

ENDPOINT = 'https://query.wikidata.org/sparql'
MIN_LINKS_GENERAL = 10
UA = 'SkwelchDataBot/1.0 (https://github.com/JustinS-collab/skwelch-data; bot) python-urllib'

# Preset -> Wikidata genre labels (English), with how strongly each points at the preset.
# A label that doesn't exist in Wikidata just finds nothing.
GENRES = {
    'acid': [('acid techno', 1), ('acid house', .7), ('acid trance', .6)],
    'peak': [('techno', 1), ('Detroit techno', 1), ('hard techno', .3)],
    'hardtechno': [('hard techno', 1), ('schranz', 1), ('industrial techno', 1)],
    'minimal': [('minimal techno', 1), ('microhouse', 1), ('minimal house', 1)],
    'dubtechno': [('dub techno', 1)],
    'melodic': [('melodic techno', 1), ('melodic house', 1)],
    'hardstyle': [('hardstyle', 1), ('euphoric hardstyle', 1), ('jumpstyle', .5)],
    'rawstyle': [('rawstyle', 1)],
    'hardcore': [('gabber', 1), ('hardcore techno', 1), ('happy hardcore', .6), ('industrial hardcore', 1)],
    'uptempo': [('frenchcore', 1), ('speedcore', 1), ('terrorcore', 1), ('uptempo hardcore', 1)],
    'liquid': [('liquid funk', 1), ('drum and bass', .4)],
    'neuro': [('neurofunk', 1), ('techstep', 1), ('darkstep', 1), ('drum and bass', .3)],
    'jumpup': [('jump-up', 1), ('drum and bass', .3)],
    'jungle': [('jungle', 1), ('breakcore', .5)],
    'dubstep': [('dubstep', .6), ('post-dubstep', .5)],
    'riddim': [('brostep', 1), ('dubstep', .4), ('riddim', .5)],
    'ukg': [('UK garage', 1), ('2-step garage', 1), ('speed garage', 1), ('bassline', .5), ('grime', .4)],
    'breaks': [('breakbeat', 1), ('big beat', 1), ('nu skool breaks', 1), ('progressive breaks', 1)],
    'futurebass': [('future bass', 1), ('melodic dubstep', .6)],
    'trap': [('phonk', 1), ('drift phonk', 1), ('festival trap', 1)],
    'uplifting': [('trance music', 1), ('uplifting trance', 1), ('vocal trance', 1), ('tech trance', 1), ('hard trance', 1)],
    'psy': [('psychedelic trance', 1), ('Goa trance', 1), ('full on', .6), ('progressive psytrance', 1)],
    'darkpsy': [('dark psytrance', 1), ('forest psytrance', 1)],
    'progtrance': [('progressive house', .7), ('progressive trance', 1)],
    'deephouse': [('deep house', 1), ('house music', .5), ('Afro house', 1), ('Chicago house', 1), ('French house', 1), ('nu-disco', .5), ('garage house', .5)],
    'techhouse': [('tech house', 1), ('house music', .3), ('tribal house', .5)],
    'basshouse': [('bass house', 1), ('fidget house', 1), ('bassline', .5)],
    'bigroom': [('big room house', 1), ('electro house', .6), ('Dutch house', 1), ('electronic dance music', .4), ('future house', .5)],
    'amapiano': [('amapiano', 1), ('gqom', .6)],
    'synthwave': [('synthwave', 1), ('darksynth', 1), ('outrun', 1), ('retrowave', 1), ('vaporwave', .5)],
    'electro': [('electro', 1), ('electronic body music', 1), ('electroclash', 1), ('electro-industrial', 1)],
    'ambient': [('ambient music', 1), ('downtempo', 1), ('trip hop', 1), ('chillwave', 1), ('dark ambient', 1), ('intelligent dance music', .5), ('vaporwave', .5)],
    'hiphop': [('hip-hop', 1), ('hip hop music', 1), ('trap music', 1), ('drill music', 1), ('contemporary R&B', 1), ('grime', .6), ('gangsta rap', 1), ('conscious hip hop', 1)],
    'pop': [('pop music', 1), ('dance-pop', 1), ('synth-pop', 1), ('electropop', 1), ('K-pop', 1), ('teen pop', 1), ('indie pop', 1), ('tropical house', .5)],
    'rock': [('rock music', 1), ('alternative rock', 1), ('indie rock', 1), ('heavy metal', 1), ('hard rock', 1), ('punk rock', 1), ('metalcore', 1), ('grunge', 1), ('progressive rock', 1), ('pop rock', .5)],
    'acoustic': [('country music', 1), ('folk music', 1), ('indie folk', 1), ('bluegrass', 1), ('Americana', 1), ('singer-songwriter', .5)],
    'jazz': [('jazz', 1), ('soul music', 1), ('blues', 1), ('funk', 1), ('neo soul', 1), ('rhythm and blues', 1)],
    'classical': [('classical music', 1), ('film score', 1), ('opera', 1), ('contemporary classical music', 1), ('minimal music', 1)],
    'latin': [('reggaeton', 1), ('Latin pop', 1), ('Afrobeats', 1), ('reggae', 1), ('dancehall', 1), ('salsa', 1), ('bachata', 1), ('cumbia', 1), ('Latin trap', 1)],
}

QUERY = """
SELECT ?a ?name ?gl ?links WHERE {
  VALUES ?gl { %s }
  ?g rdfs:label ?gl .
  ?a wdt:P136 ?g ;
     wikibase:sitelinks ?links .
  { ?a wdt:P31 wd:Q5 } UNION { ?a wdt:P31/wdt:P279* wd:Q215380 }
  { ?a rdfs:label ?name } UNION { ?a skos:altLabel ?name }
  FILTER(LANG(?name) = "en")
}
"""


def sparql(q, tries=5):
    body = urllib.parse.urlencode({'query': q, 'format': 'json'}).encode()
    for attempt in range(tries):
        req = urllib.request.Request(ENDPOINT, data=body, headers={
            'User-Agent': UA,
            'Accept': 'application/sparql-results+json',
            'Accept-Encoding': 'gzip',
            'Content-Type': 'application/x-www-form-urlencoded',
        })
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                raw = r.read()
                if r.headers.get('Content-Encoding') == 'gzip':
                    raw = gzip.decompress(raw)
                return json.loads(raw)['results']['bindings']
        except urllib.error.HTTPError as e:
            wait = int(e.headers.get('Retry-After') or 30) if e.code in (429, 503) else 20
            print(f'  HTTP {e.code}, waiting {wait}s', flush=True)
            time.sleep(wait)
        except Exception as e:  # timeouts and the like
            print(f'  {type(e).__name__}: {e}, waiting 20s', flush=True)
            time.sleep(20)
    raise SystemExit('Wikidata kept failing; keeping the last list')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--curated', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--label', default=time.strftime('%Y-%m-%d'))
    ap.add_argument('--stats', default='stats.md')
    a = ap.parse_args()

    # Which presets each genre label points at
    label_mix = collections.defaultdict(dict)
    for preset, items in GENRES.items():
        assert preset in PRESETS, preset
        for label, w in items:
            label_mix[label][preset] = max(w, label_mix[label].get(preset, 0))

    counts = collections.defaultdict(lambda: collections.defaultdict(float))  # artist id -> preset -> weight
    names = collections.defaultdict(set)
    links = {}
    found = collections.Counter()
    labels = sorted(label_mix)
    for i in range(0, len(labels), 6):
        chunk = labels[i:i + 6]
        q = QUERY % ' '.join(json.dumps(l) + '@en' for l in chunk)
        rows = sparql(q)
        seen = set()
        for r in rows:
            aid = r['a']['value']
            gl = r['gl']['value']
            names[aid].add(r['name']['value'])
            links[aid] = int(r.get('links', {}).get('value', 0) or 0)
            if (aid, gl) in seen:
                continue  # one vote per artist per genre, whatever its number of names
            seen.add((aid, gl))
            found[gl] += 1
            for p, w in label_mix[gl].items():
                counts[aid][p] += w
        print(f'  {", ".join(chunk)}: {len(rows):,} rows', flush=True)
        time.sleep(3)  # go easy on the service

    # Every electronic artist stays; for pop, rock, jazz and so on, only the well-known ones (Wikipedia
    # articles in several languages), which keeps the list small enough to sit in the phone's memory.
    general = {'hiphop', 'pop', 'rock', 'acoustic', 'jazz', 'classical', 'latin', 'talk'}
    out = {}
    merged = collections.defaultdict(lambda: collections.defaultdict(float))
    dropped = 0
    for aid, mix in counts.items():
        lead = max(mix, key=mix.get)
        if lead in general and links.get(aid, 0) < MIN_LINKS_GENERAL:
            dropped += 1
            continue
        for n in names[aid]:
            k = normalise(n)
            if k and k not in SKIP and len(k) <= 80:
                for p, w in mix.items():
                    merged[k][p] += w
    for k, mix in merged.items():
        e = encode(mix)
        if e:
            out[k] = e

    cur = json.load(open(a.curated, encoding='utf-8'))
    by = collections.defaultdict(list)
    for p, ns in cur.items():
        if p.startswith('_'):
            continue
        assert p in PRESETS, p
        for n in ns:
            by[normalise(n)].append(p)
    for k, ps in by.items():
        ps = list(dict.fromkeys(ps))[:3]
        out[k] = ','.join(f'{p}:{100 // len(ps)}' for p in ps)

    doc = {'v': a.label, 'src': 'Wikidata (CC0) ' + a.label + ' + curated list', 'n': len(out), 'a': dict(sorted(out.items()))}
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=True, separators=(',', ':'))

    per = collections.Counter(e.split(':')[0] for e in out.values())
    with open(a.stats, 'w', encoding='utf-8') as f:
        f.write(f'# {a.label}\n\n{len(out):,} artist names ({len(counts) - dropped:,} Wikidata artists kept, {dropped:,} lesser-known non-electronic left out; {len(by):,} hand-checked)\n\n## Lead preset\n\n')
        for p in PRESETS:
            f.write(f'- {p}: {per.get(p, 0):,}\n')
        f.write('\n## Artists per Wikidata genre\n\n')
        for l in labels:
            f.write(f'- {l}: {found.get(l, 0):,}\n')
    print(f'Wrote {a.out}: {len(out):,} names from {len(counts):,} artists', flush=True)


if __name__ == '__main__':
    main()
