# dart-coauth-viz

Co-author network of a publication list (the DART website's `dart-publications.json`), as:

- **a video**: the network growing year by year, 2001 to the latest year, then a hold on the
  whole network with notes on the separate groups (MP4, 1920×1080, about 38 s)
- **a still**: the last frame of the video (PNG)
- **an interactive web page**: a folder of four static files to open in a browser or put on any
  static site (see *Putting the web page online*)

One dot per author, one line per pair who share a paper. Dot colour is the science domain most
of that author's papers fall in; dot size is their number of papers. Named authors show their
affiliation as of the year on screen, from OpenAlex. Each organization's first appearance is
flagged.

## Install

Python 3.11 or later. The video also needs [ffmpeg](https://ffmpeg.org) on your `PATH`.

```bash
cd dart_coauth_viz
python3 -m venv .venv
source .venv/bin/activate
.venv/bin/pip install -e .
```

This installs `numpy`, `networkx` and `matplotlib`, and the `dart-coauth-viz` command.

## Use

```bash
dart-coauth-viz all path/to/dart-publications.json -o out
```

This writes:

| File | What |
|---|---|
| `out/web/` | the web page: `index.html`, `style.css`, `app.js`, `data.js` |
| `out/coauthor_network_dark_pairs.mp4` | the video |
| `out/coauthor_network_dark_pairs.png` | its last frame |
| `out/cache/` | OpenAlex lookups and node positions (keep it; see *Cache*) |

Or one piece at a time:

```bash
dart-coauth-viz web   pubs.json -o out          # web page only (a few seconds)
dart-coauth-viz still pubs.json -o out          # PNG only (a few seconds)
dart-coauth-viz video pubs.json -o out          # MP4 + PNG of its last frame (2-3 minutes)
dart-coauth-viz fetch pubs.json -o out          # only update the OpenAlex cache
```

Options:

| Option | |
|---|---|
| `-c, --config FILE` | TOML settings file (see below) |
| `-o, --out DIR` | output folder (default `./coauthor_viz`) |
| `--cache DIR` | cache folder (default `<out>/cache`) |
| `--theme dark\|light\|both` | video and still theme (default dark) |
| `--counter pairs\|links\|both` | extra side-panel counts: pairs on 2+ papers, all co-author links, or both (default pairs) |
| `--first-year`, `--last-year` | year range; default is the earliest year to the latest, but not past the current year (so in-press papers dated next year are left out) |
| `--offline` | don't contact OpenAlex; use the cache as it is |
| `--relayout` | recompute node positions from scratch |
| `--fps`, `--seconds-per-year` | video timing (default 30 and 1.2) |
| `fetch --refresh` | look up every DOI again |
| `web --web-out DIR` | put the page somewhere other than `<out>/web` |

`python -m dart_coauth_viz ...` works the same as `dart-coauth-viz ...`.

### To reproduce the AMS 2027 versions exactly

`dart_cache/` holds the OpenAlex lookups and node positions used for the talk, and
`example_config.toml` points at it:

```bash
dart-coauth-viz all -c example_config.toml --counter both
```

With a fresh cache the network has the same structure but a different layout, and the
affiliations are whatever OpenAlex says on the day.

## Settings

Defaults reproduce the DART versions. To change any of them, copy `example_config.toml` and pass
it with `-c`. The main ones:

| Setting | Default | |
|---|---|---|
| `team` | Moha Gharamti, Brett Raczka, Jeffrey L. Anderson | always labelled: `"surname\|first name" = "Name to show"` |
| `n_labels` | 12 | also label this many of the most-published authors |
| `affiliation_override` | Jeff Anderson = NSF NCAR | fixed affiliation, whatever OpenAlex says |
| `short_names` | (built in) | extra labels for long institution names |
| `org_skip` | none | organizations never shown |
| `domain_overrides` | the DART corrections | CSV of hand-set science domains (`title_match,domain,note`) |
| `callout_title` | "Ocean & ENSO prediction with CESM" | name of the largest separate group; `""` = from its first paper |
| `group_topics` | (built in) | short names for the other separate groups |
| `title` | "DART co-authors" | heading on the video and the page |

The author key in `team` and `affiliation_override` is the merged surname and first name, in
lower case without accents: `"elgharamti|mohamad"`. If a name doesn't match anyone, the run
prints a warning that lists it.

From Python:

```python
from dart_coauth_viz import load_config, load_data, Scene, video, still, export_web

cfg = load_config("example_config.toml", out_dir="out")   # or load_config(pubs="pubs.json")
data = load_data(cfg)                 # read the list, fetch missing affiliations
export_web(data)                      # out/web/
scene = Scene(data, "dark", counter="both")
video(scene, "dark")                  # out/coauthor_network_dark_both.mp4
still(scene, "dark")                  # out/coauthor_network_dark_both.png
```

## How it works

1. **Papers** (`pubs.py`): journal articles and book chapters with a year, duplicates removed,
   as on the website's Publications page. Each gets a science domain from title and abstract
   keywords, then the hand corrections in `domain_overrides`.
2. **Authors** (`graph.py`): name variants merged within a surname ("J. L. Anderson",
   "Jeff Anderson" → Jeffrey Anderson). An initial that could be more than one person stays
   separate rather than guess.
3. **Affiliations** (`openalex.py`, `affiliations.py`): looked up in OpenAlex by DOI. Each
   author's label changes only when a new institution is the clear majority over their papers
   in the last 3 years, so labels don't flicker.
4. **Layout** (`graph.py`): spring layout of the final network, with separate groups on a
   ring around it. Positions are cached so the video, the still and the page match, and
   authors stay put as the network grows.
5. **Scene** (`scene.py`): label, note and pop-up placement, and drawing a frame.
   `render.py` makes the video and still; `web.py` writes the page's `data.js`.

## Cache

`<cache>/openalex_works.json` holds the OpenAlex records. Only DOIs that are missing are looked
up, so later runs are quick and work offline. `<cache>/coauthor_layout.json` holds node
positions. New authors get a fresh layout of the whole network, which moves everyone, so keep
this file if you want the picture to stay recognisable from year to year.

## Putting the web page online

The page needs no server code and no build step, so any static host works:

- **DART website (Hugo)**: copy the four files in `out/web/` to `dart-web/static/coauthors/`.
  The page is then at `https://dart.ucar.edu/coauthors/`. Link to it with a trailing slash.
- **GitHub Pages**: push the four files to a repository, then turn on Pages
  (Settings → Pages → Deploy from a branch).

To update, re-run `dart-coauth-viz web` and copy `data.js` again. The other three files only
change when the package does.

## Test

```bash
.venv/bin/pip install pytest && .venv/bin/pytest tests
```

The test runs offline on a tiny made-up publication list.
