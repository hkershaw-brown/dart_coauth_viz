"""Author affiliations from OpenAlex, looked up by DOI and cached in <cache>/openalex_works.json:
{doi: [ {name, position, institutions: [display name], raw: [printed affiliation]} ] or null}.
Only DOIs not already in the cache are fetched, so re-runs are quick and work offline.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.parse
import urllib.request

from .config import Config

API = "https://api.openalex.org/works"


def _fetch(dois, user_agent):
    q = "|".join("https://doi.org/" + d for d in dois)
    url = f"{API}?per-page=50&select=doi,authorships&filter=doi:" + urllib.parse.quote(q, safe=":/|")
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    for attempt in range(4):
        try:
            return json.load(urllib.request.urlopen(req, timeout=60))["results"]
        except Exception as e:  # network hiccup or rate limit: back off and retry
            print("  retry:", e, file=sys.stderr)
            time.sleep(3 * (attempt + 1))
    return []


def cache_path(cfg: Config):
    return cfg.cache / "openalex_works.json"


def load_works(cfg: Config) -> dict:
    p = cache_path(cfg)
    return json.loads(p.read_text()) if p.exists() else {}


def update_cache(cfg: Config, dois, refresh=False, log=print) -> dict:
    """Fetch the DOIs missing from the cache (all of them with refresh=True); return the cache."""
    path = cache_path(cfg)
    cache = {} if refresh else load_works(cfg)
    todo = sorted({d.lower() for d in dois if d} - set(cache))
    if todo:
        log(f"OpenAlex: looking up {len(todo)} DOIs")
    for i in range(0, len(todo), 40):
        chunk = todo[i:i + 40]
        for w in _fetch(chunk, cfg.openalex_user_agent):
            d = (w.get("doi") or "").lower().replace("https://doi.org/", "")
            cache[d] = [dict(name=a["author"].get("display_name", ""), position=a.get("author_position"),
                             institutions=[x["display_name"] for x in a.get("institutions", [])],
                             raw=a.get("raw_affiliation_strings", []))
                        for a in w.get("authorships", [])]
        for d in chunk:
            cache.setdefault(d, None)   # not in OpenAlex
        log(f"  {min(i + 40, len(todo))}/{len(todo)}")
        time.sleep(0.3)
    if todo or refresh:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cache, indent=0))
    have = sum(1 for v in cache.values() if v)
    log(f"OpenAlex: {have}/{len(cache)} DOIs have author records")
    return cache
