#!/usr/bin/env python3
"""
Builds artists.json for the Skwelch app from Discogs data dumps you've downloaded yourself.
(The monthly job uses wikidata_artists.py: Discogs doesn't serve its dumps to automated downloads
from cloud machines, and that's their call. This stays for a local run on files you fetched by hand.)

Sources
  * Discogs monthly data dumps (CC0, https://data.discogs.com): every release's credited artists,
    remixers and styles. Electronic styles come from the releases dump; other music (pop, rock, jazz...)
    from the much smaller masters dump.
  * curated.json: a hand-checked list that wins over the counts.

The app only ever uses this as a hint (it nudges the genre guess; the sound still decides), and it
checks the file before using it. See README.md.

Usage
  python build_artists.py --curated curated.json --out artists.json \
      [--releases URL_OR_PATH] [--masters URL_OR_PATH] [--label 2026-11-01]
"""
import argparse
import collections
import gzip
import json
import re
import shutil
import subprocess
import sys
import time
import unicodedata

PRESETS = [
    'acid', 'peak', 'hardtechno', 'minimal', 'dubtechno', 'melodic',
    'hardstyle', 'rawstyle', 'hardcore', 'uptempo',
    'liquid', 'neuro', 'jumpup', 'jungle',
    'dubstep', 'riddim', 'ukg', 'breaks', 'futurebass', 'trap',
    'uplifting', 'psy', 'darkpsy', 'progtrance',
    'deephouse', 'techhouse', 'basshouse', 'bigroom', 'amapiano',
    'synthwave', 'electro', 'ambient',
    'hiphop', 'pop', 'rock', 'acoustic', 'jazz', 'classical', 'latin', 'talk',
]

# Discogs styles (on releases in the Electronic genre) -> presets. Unknown styles are ignored and
# listed in stats.md, so this can be refined.
STYLES = {
    'Acid': {'acid': 1}, 'Acid House': {'acid': .7, 'deephouse': .3},
    'Techno': {'peak': 1}, 'Hard Techno': {'hardtechno': 1}, 'Schranz': {'hardtechno': 1},
    'Industrial': {'hardtechno': .5, 'electro': .5},
    'Minimal': {'minimal': 1}, 'Minimal Techno': {'minimal': 1}, 'Microhouse': {'minimal': 1},
    'Dub Techno': {'dubtechno': 1}, 'Deep Techno': {'dubtechno': .5, 'peak': .5},
    'Melodic Techno': {'melodic': 1}, 'Melodic House': {'melodic': 1},
    'Hardstyle': {'hardstyle': 1}, 'Jumpstyle': {'hardstyle': .5}, 'Rawstyle': {'rawstyle': 1},
    'Hardcore': {'hardcore': 1}, 'Gabber': {'hardcore': 1}, 'Happy Hardcore': {'hardcore': .5},
    'Speedcore': {'uptempo': 1}, 'Frenchcore': {'uptempo': 1}, 'Terrorcore': {'uptempo': 1},
    'Drum n Bass': {'liquid': .4, 'neuro': .3, 'jumpup': .3}, 'Liquid Funk': {'liquid': 1},
    'Neurofunk': {'neuro': 1}, 'Techstep': {'neuro': 1}, 'Darkstep': {'neuro': 1}, 'Jump Up': {'jumpup': 1},
    'Jungle': {'jungle': 1}, 'Breakcore': {'jungle': .5},
    'Dubstep': {'dubstep': .6, 'riddim': .4}, 'Brostep': {'riddim': 1},
    'UK Garage': {'ukg': 1}, 'Speed Garage': {'ukg': 1}, 'Garage House': {'deephouse': .5, 'ukg': .5},
    'Bassline': {'ukg': .5, 'basshouse': .5}, 'Grime': {'ukg': .5, 'hiphop': .5},
    'Breakbeat': {'breaks': 1}, 'Breaks': {'breaks': 1}, 'Big Beat': {'breaks': 1},
    'Progressive Breaks': {'breaks': 1}, 'Nu Skool Breaks': {'breaks': 1},
    'Future Bass': {'futurebass': 1}, 'Trap': {'trap': 1}, 'Phonk': {'trap': 1},
    'Trance': {'uplifting': 1}, 'Hard Trance': {'uplifting': 1}, 'Tech Trance': {'uplifting': 1},
    'Psy-Trance': {'psy': 1}, 'Goa Trance': {'psy': 1}, 'Dark Psy': {'darkpsy': 1}, 'Forest': {'darkpsy': 1},
    'Progressive Trance': {'progtrance': 1}, 'Progressive House': {'progtrance': .7, 'melodic': .3},
    'Deep House': {'deephouse': 1}, 'House': {'deephouse': .5, 'techhouse': .5}, 'Afro House': {'deephouse': 1},
    'Nu-Disco': {'deephouse': .5}, 'Tech House': {'techhouse': 1}, 'Tribal House': {'techhouse': .5},
    'Bass House': {'basshouse': 1}, 'Fidget House': {'basshouse': 1},
    'Electro House': {'bigroom': .6, 'basshouse': .4}, 'Big Room': {'bigroom': 1}, 'EDM': {'bigroom': 1},
    'Amapiano': {'amapiano': 1},
    'Synthwave': {'synthwave': 1}, 'Darksynth': {'synthwave': 1}, 'Vaporwave': {'synthwave': .5, 'ambient': .5},
    'Electro': {'electro': 1}, 'EBM': {'electro': 1}, 'Electroclash': {'electro': 1},
    'Ambient': {'ambient': 1}, 'Downtempo': {'ambient': 1}, 'Trip Hop': {'ambient': 1}, 'Chillwave': {'ambient': 1},
    'Dark Ambient': {'ambient': 1}, 'IDM': {'ambient': .5, 'electro': .5},
    'Synth-pop': {'pop': 1}, 'Europop': {'pop': 1}, 'Dance-pop': {'pop': 1}, 'Electropop': {'pop': 1},
}

# Top-level Discogs genres (for music outside Electronic, from the masters dump) -> presets.
GENRES = {
    'Hip Hop': {'hiphop': 1}, 'Pop': {'pop': 1}, 'Rock': {'rock': 1},
    'Folk, World, & Country': {'acoustic': 1}, 'Jazz': {'jazz': 1}, 'Funk / Soul': {'jazz': 1},
    'Blues': {'jazz': 1}, 'Classical': {'classical': 1}, 'Stage & Screen': {'classical': 1},
    'Latin': {'latin': 1}, 'Reggae': {'latin': 1}, 'Non-Music': {'talk': 1},
}

SKIP = {'various', 'unknown artist', 'traditional', 'anonymous', 'no artist', 'none', 'unknown'}
MIN_WEIGHT = 3.0       # releases (weighted) before an artist is listed
MIN_SHARE = 0.15       # a preset needs this share of an artist's releases
MAX_ARTISTS = 60000    # keeps the file around 2-3 MB


def normalise(name):
    """Must match ArtistBook.norm() in the app exactly (see tests in README)."""
    if not name:
        return ''
    n = re.sub(r'\s*\(\d+\)$', '', name.strip())          # Discogs "Name (2)"
    m = re.match(r'^(.*),\s*the$', n, re.I)                 # "Prodigy, The"
    if m:
        n = 'the ' + m.group(1)
    n = unicodedata.normalize('NFKD', n)
    n = ''.join(c for c in n if not unicodedata.combining(c)).lower()
    n = n.replace('ø', 'o').replace('æ', 'ae').replace('ß', 'ss').replace('đ', 'd').replace('ł', 'l')
    n = re.sub(r'[^a-z0-9]+', ' ', n).strip()
    if n.startswith('the '):
        n = n[4:]
    return n


def open_stream(src):
    """A decompressed XML stream from a URL (streamed, never stored) or a local .gz file."""
    if src.startswith('http'):
        dec = 'pigz -dc' if shutil.which('pigz') else 'gzip -dc'
        ua = 'SkwelchDataBot/1.0 (https://github.com/JustinS-collab/skwelch-data; bot)'
        p = subprocess.Popen(['bash', '-o', 'pipefail', '-c', f'curl -sSfL --retry 5 -A "{ua}" "{src}" | {dec}'],
                             stdout=subprocess.PIPE, bufsize=1 << 20)
        return p.stdout, p
    return gzip.open(src, 'rb'), None


def iter_items(src, tag):
    from lxml import etree
    f, proc = open_stream(src)
    for _, el in etree.iterparse(f, events=('end',), tag=tag, huge_tree=True, recover=True):
        yield el
        el.clear()
        while el.getprevious() is not None:
            del el.getparent()[0]
    if proc is not None and proc.wait() != 0:
        raise SystemExit(f'Download or decompression failed for {src}')


def credited(el):
    """(main artist names, remixer names) on a release or master."""
    mains = [a.findtext('name') for a in el.findall('./artists/artist')]
    remixers = []
    for a in el.findall('./extraartists/artist') + el.findall('./tracklist/track/extraartists/artist'):
        if 'remix' in (a.findtext('role') or '').lower():
            remixers.append(a.findtext('name'))
    return [m for m in mains if m], [r for r in remixers if r]


def add(counts, names, mix, w):
    for n in set(normalise(x) for x in names):
        if not n or n in SKIP or len(n) > 80:
            continue
        c = counts[n]
        for p, v in mix.items():
            c[p] += v * w


def mix_of(items, table):
    mapped = [table[i] for i in items if i in table]
    if not mapped:
        return None
    out = collections.defaultdict(float)
    for m in mapped:
        for p, v in m.items():
            out[p] += v / len(mapped)
    return out


def run_releases(src, counts, unknown, log_every=500000):
    n = kept = 0
    t0 = time.time()
    for el in iter_items(src, 'release'):
        n += 1
        genres = [g.text for g in el.findall('./genres/genre')]
        if 'Electronic' in genres:
            styles = [s.text for s in el.findall('./styles/style')]
            mix = mix_of(styles, STYLES)
            if mix is None:
                for s in styles:
                    unknown[s] += 1
            else:
                for s in styles:
                    if s not in STYLES:
                        unknown[s] += 1
                mains, remixers = credited(el)
                add(counts, mains, mix, 1.0)
                add(counts, remixers, mix, 0.5)
                kept += 1
        if n % log_every == 0:
            print(f'  releases: {n:,} read, {kept:,} electronic used, {len(counts):,} artists, {time.time() - t0:.0f}s', flush=True)
    print(f'  releases done: {n:,} read, {kept:,} used', flush=True)


def run_masters(src, counts, log_every=500000):
    n = kept = 0
    for el in iter_items(src, 'master'):
        n += 1
        genres = [g.text for g in el.findall('./genres/genre')]
        if 'Electronic' in genres:
            continue  # counted from the releases dump
        mix = mix_of(genres, GENRES)
        if mix is None:
            continue
        mains, _ = credited(el)
        add(counts, mains, mix, 1.0)
        kept += 1
        if n % log_every == 0:
            print(f'  masters: {n:,} read, {kept:,} used', flush=True)
    print(f'  masters done: {n:,} read, {kept:,} used', flush=True)


def encode(mix):
    tot = sum(mix.values())
    top = sorted(((v / tot, p) for p, v in mix.items() if v / tot >= MIN_SHARE), reverse=True)[:3]
    if not top:
        return None
    s = sum(v for v, _ in top)
    parts = []
    for v, p in top:
        pct = max(1, min(100, round(100 * v / s)))
        parts.append(f'{p}:{pct}')
    return ','.join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--curated', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--releases')
    ap.add_argument('--masters')
    ap.add_argument('--label', default='curated')
    ap.add_argument('--stats', default='stats.md')
    a = ap.parse_args()

    counts = collections.defaultdict(lambda: collections.defaultdict(float))
    unknown = collections.Counter()
    if a.releases:
        print('Reading releases:', a.releases, flush=True)
        run_releases(a.releases, counts, unknown)
    if a.masters:
        print('Reading masters:', a.masters, flush=True)
        run_masters(a.masters, counts)

    listed = sorted(((sum(m.values()), n) for n, m in counts.items() if sum(m.values()) >= MIN_WEIGHT), reverse=True)
    out = {}
    for w, n in listed[:MAX_ARTISTS]:
        e = encode(counts[n])
        if e:
            out[n] = e

    # The hand-checked list wins
    cur = json.load(open(a.curated, encoding='utf-8'))
    by_artist = collections.defaultdict(list)
    for preset, names in cur.items():
        if preset.startswith('_'):
            continue
        if preset not in PRESETS:
            raise SystemExit(f'curated.json: unknown preset {preset}')
        for name in names:
            by_artist[normalise(name)].append(preset)
    for n, ps in by_artist.items():
        ps = list(dict.fromkeys(ps))[:3]
        share = 100 // len(ps)
        out[n] = ','.join(f'{p}:{share}' for p in ps)

    doc = {
        'v': a.label,
        'src': ('Discogs data dumps (CC0) ' + a.label + ' + curated list') if a.releases or a.masters else 'curated list',
        'n': len(out),
        'a': dict(sorted(out.items())),
    }
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=True, separators=(',', ':'))

    per = collections.Counter(e.split(':')[0] for e in out.values())
    with open(a.stats, 'w', encoding='utf-8') as f:
        f.write(f'# {a.label}\n\n{len(out):,} artists ({len(by_artist):,} hand-checked)\n\n## Lead preset\n\n')
        for p in PRESETS:
            f.write(f'- {p}: {per.get(p, 0):,}\n')
        f.write('\n## Electronic styles not mapped (most common)\n\n')
        for s, c in unknown.most_common(60):
            f.write(f'- {s}: {c:,}\n')
    print(f'Wrote {a.out}: {len(out):,} artists', flush=True)


if __name__ == '__main__':
    sys.exit(main())
