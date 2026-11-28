# skwelch-data

The artist list behind **Skwelch**'s Auto mode: which genre presets an artist's music usually leans to.
Skwelch reads the artist (and any remixer) from Now playing and uses this list as a *hint*. The sound
analysis still decides.

- `artists.json`: the list the app downloads (about once a month). Names are normalised
  (accents and punctuation stripped, lower case, no leading "the"), values are presets with a share:
  `"anyma": "melodic:100"`.
- `curated.json`: a hand-checked list. It wins over the counts. Edit it to fix an artist.
- `wikidata_artists.py`: builds the list. `check_list.py` runs the same checks the app does.

## Where the data comes from

Genres come from **[Wikidata](https://www.wikidata.org)**, whose structured data is released under
**CC0** (public domain): each artist's listed genres (property P136) are mapped onto Skwelch's presets
(`wikidata_artists.py`). The job identifies itself as a bot, runs one query at a time with pauses, and
backs off when asked, as Wikidata's query service requests.

A GitHub Action rebuilds the list on the 4th of each month, and whenever `curated.json` changes.
`build_artists.py` can also build from Discogs' CC0 data dumps you've downloaded yourself.

## Privacy

The app downloads `artists.json` like any web file. It sends nothing about you or your music.
