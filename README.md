# skwelch-data

The artist list behind **Skwelch**'s Auto mode: which genre presets an artist's music usually leans to.
Skwelch reads the artist (and any remixer) from Now playing and uses this list as a *hint*. The sound
analysis still decides.

- `artists.json`: the list the app downloads (about once a month). Names are normalised
  (accents and punctuation stripped, lower case, no leading "the"), values are presets with a share:
  `"anyma": "melodic:100"`.
- `curated.json`: a hand-checked list. It wins over the counts. Edit it to fix an artist.
- `build_artists.py`: builds the list. `check_list.py` runs the same checks the app does.

## Where the data comes from

Counts come from the **[Discogs](https://www.discogs.com) monthly data dumps**
(https://data.discogs.com), released under **CC0** (no rights reserved). Electronic releases are
counted by their Discogs styles (Acid, Psy-Trance, Hardstyle...); other music by top-level genre from
the masters dump. Skwelch isn't affiliated with Discogs.

A GitHub Action rebuilds the list on the 4th of each month, and whenever `curated.json` changes.

## Privacy

The app downloads `artists.json` like any web file. It sends nothing about you or your music.
