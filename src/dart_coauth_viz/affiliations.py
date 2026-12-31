"""Author affiliations over time and each organization's first appearance, from the OpenAlex cache.

Each OpenAlex authorship is matched to an author key by surname (falling back to author position when
the author lists are the same length). OpenAlex often lists secondary institutions (UCAR next to NCAR,
NOAA next to a NOAA lab), so to keep labels steady:
  - each paper gives one institution: of those listed, the one the author lists most often overall
  - the label changes only when a new institution is the clear majority over the author's papers in
    the previous Config.affiliation_window years (a tie keeps the current label)
"""
from __future__ import annotations

import collections
import re

from .config import Config
from .graph import strip_accents

_COUNTRY = r" \((United States|United Kingdom|Saudi Arabia|China|Germany|France|Japan|Canada|India|Italy|Spain)\)$"


def short(name: str, cfg: Config) -> str:
    """Display label for an OpenAlex institution name."""
    name = re.sub(_COUNTRY, "", name)
    if name in cfg.short_names:
        return cfg.short_names[name]
    if name.startswith("NSF NCAR") or "National Center for Atmospheric Research" in name:
        return "NSF NCAR"
    n = re.sub(r"^The ", "", name)
    n = re.sub(r"^University of ", "Univ. of ", n)
    n = re.sub(r" University$", " Univ.", n)
    return n


def _norm(s):
    return re.sub(r"[^a-z]", "", strip_accents(s))


_STOP = set("university univ universite universidad universita universitat institute institut instituto istituto "
            "national laboratory laboratoire research center centre centro of the and for de del della des du la le "
            "di et und fur science sciences technology state college school department division".split())


def printed(full, raw):
    """Does this author's printed affiliation (OpenAlex raw strings) name institution `full`?"""
    text = re.sub(r"[^a-z0-9 ]", " ", strip_accents(" ".join(raw)))
    words = re.sub(r"[^a-z0-9 ]", " ", strip_accents(full)).split()
    acr = "".join(w[0] for w in words if w not in ("of", "the", "and", "for", "de"))
    return any(len(w) > 3 and w not in _STOP and w in text for w in words) or \
        (len(acr) >= 3 and acr in text.replace(" ", ""))


def _match(fam, j, authorships, n_keys):
    """The OpenAlex authorship for author surname `fam` at position j."""
    last = lambda a: _norm(a["name"].split()[-1]) if a["name"].split() else ""
    hit = [a for a in authorships if last(a) == fam]
    if not hit and len(fam) >= 4:
        hit = [a for a in authorships if fam in _norm(a["name"])]
    if len(hit) > 1 and j < len(authorships) and authorships[j] in hit:
        return authorships[j]
    if hit:
        return hit[0]
    return authorships[j] if len(authorships) == n_keys else None


def _names(a, cfg):
    names = {short(x, cfg) for x in a["institutions"]} - cfg.org_skip
    return (names - cfg.generic_orgs) or names


def timelines(P, works, cfg: Config):
    """{author key: [(time, label)]}: when each author's affiliation changes."""
    seen = collections.defaultdict(list)  # key -> [(time, {short institutions})]
    for p in P:
        au = works.get(p.get("doi", ""))
        if not au:
            continue
        for j, k in enumerate(p["authors"]):
            if k in cfg.affiliation_override:
                seen[k].append((p["time"], {cfg.affiliation_override[k]}))
                continue
            a = _match(k[0], j, au, len(p["authors"]))
            if a and a["institutions"]:
                names = _names(a, cfg)
                if names:
                    seen[k].append((p["time"], names))
    out = {}
    for k, rows in seen.items():
        rows.sort(key=lambda r: r[0])
        career = collections.Counter(n for _, names in rows for n in names)
        primary = [(t, max(sorted(names), key=lambda n: career[n])) for t, names in rows]
        steps = [primary[0]]
        for t, _ in primary[1:]:
            recent = collections.Counter(n for tt, n in primary
                                         if t - cfg.affiliation_window < tt <= t).most_common()
            top = recent[0]
            clear = len(recent) == 1 or top[1] > recent[1][1]
            if clear and top[0] != steps[-1][1]:
                steps.append((t, top[0]))
        out[k] = steps
    return out


def new_orgs(P, works, cfg: Config):
    """[(time, organization, author key)] for each organization's first appearance: the first paper
    on which any author lists it. The author is one whose printed affiliation names it where possible
    (OpenAlex sometimes attaches a co-author's institution to the wrong person)."""
    first = {}
    for p in sorted(P, key=lambda p: p["time"]):
        au = works.get(p.get("doi", ""))
        if not au:
            continue
        cand = {}  # short name -> [(not printed?, position, key)]
        for j, k in enumerate(p["authors"]):
            if k in cfg.affiliation_override:
                cand.setdefault(cfg.affiliation_override[k], []).append((False, j, k))
                continue
            a = _match(k[0], j, au, len(p["authors"]))
            if not a or not a["institutions"]:
                continue
            full = {short(x, cfg): x for x in a["institutions"] if short(x, cfg) not in cfg.org_skip}
            keep = {n: f for n, f in full.items() if n not in cfg.generic_orgs} or full
            for n, f in keep.items():
                cand.setdefault(n, []).append((not printed(f, a["raw"]) if a["raw"] else False, j, k))
        for n in sorted(cand):
            if n not in first:
                first[n] = (p["time"], n, min(cand[n])[2])
    return sorted(first.values(), key=lambda e: e[0])


def paper_orgs(P, works, cfg: Config):
    """For each paper, {author key: {short institution names}} by the same rules as new_orgs."""
    out = []
    for p in P:
        au = works.get(p.get("doi", "")) or []
        row = {}
        for j, k in enumerate(p["authors"]):
            if k in cfg.affiliation_override:
                row[k] = {cfg.affiliation_override[k]}
                continue
            a = _match(k[0], j, au, len(p["authors"])) if au else None
            if not a or not a["institutions"]:
                continue
            names = _names(a, cfg)
            if names:
                row[k] = names
        out.append(row)
    return out


def aliases(labels, works, cfg: Config):
    """{label: [full OpenAlex names shown under it]}, so a search for the full name finds the label."""
    alias = {}
    for auths in works.values():
        for au in auths or []:
            for full in au.get("institutions", []):
                lab = short(full, cfg)
                if lab in labels and full != lab:
                    alias.setdefault(lab, set()).add(full)
    return {k: sorted(v) for k, v in sorted(alias.items())}
