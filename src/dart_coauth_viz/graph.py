"""Authors, papers and the co-author graph.

Author names are merged within a surname:
  - accents, case and punctuation ignored ("JEFFREY", "Jeffrey L." -> jeffrey)
  - a nickname that is a prefix of a longer first name merges into it (jeff -> jeffrey)
  - an initial-only form merges into the one full first name in that surname with that
    initial; if there are several (Wang Y.), it stays a separate node rather than guess
Config.surname_aliases covers surnames written two ways.

build() returns (authors, papers):
  authors: {key: dict(name, papers=[paper idx], first=time, domains=Counter)}
  papers:  [dict(time, year, domain, authors=[keys], title, doi)]
"""
from __future__ import annotations

import collections
import json
import math
import re
import unicodedata

import networkx as nx
import numpy as np

from .config import Config
from .pubs import EXCLUDE, classify, load_pubs, read_overrides


def strip_accents(s):
    return "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch)).lower()


def _first(a):
    """(first name with hyphen parts joined, initials signature): 'Han-Li' -> ('hanli', 'hl'),
    'H.-L.' -> ('h', 'hl'), 'Jeffrey L.' -> ('jeffrey', 'jl')."""
    g = strip_accents(a.get("given", "")).strip()
    words = [w for w in re.split(r"[\s.]+", g) if w]
    if not words:
        return ("", "")
    parts = [x for x in words[0].split("-") if x]
    first = "".join(parts) if all(len(x) > 1 for x in parts) else (parts[0] if parts else "")
    sig = "".join(x[0] for w in words for x in w.split("-") if x)
    return (first, sig)


def _when(p):
    dp = p["issued"]["date-parts"][0]
    y = int(dp[0])
    m = int(dp[1]) if len(dp) > 1 and str(dp[1]).isdigit() else None
    return y, m


def build(cfg: Config, warn=print):
    pubs = load_pubs(cfg.pubs)
    over = read_overrides(cfg.domain_overrides, [p.get("title", "") for p in pubs], warn=warn)

    def fam_of(a):
        f = re.sub(r"[^a-z]", "", strip_accents(a.get("family", "")))
        return cfg.surname_aliases.get(f, f)

    forms = collections.defaultdict(set)   # surname -> first-name forms seen
    for p in pubs:
        for a in p.get("author", []):
            if a.get("family"):
                forms[fam_of(a)].add(_first(a))

    def canon(fam, form):
        first, sig = form
        full_forms = [f for f in forms[fam] if len(f[0]) > 1]
        if len(first) > 1:
            longer = {f[0] for f in full_forms if len(f[0]) > len(first) and f[0].startswith(first)}
            return longer.pop() if len(longer) == 1 else first
        # initials only: the one full first name whose initials start the same way
        for ok in (lambda f: f[1].startswith(sig), lambda f: sig.startswith(f[1])):
            match = {canon(fam, f) for f in full_forms if ok(f)}
            if match:
                return match.pop() if len(match) == 1 else sig
        return sig

    authors, papers = {}, []
    for i, p in enumerate(pubs):
        dom = over.get(i) or classify(p)
        if dom == EXCLUDE:
            continue
        y, m = _when(p)
        # papers without a month are spread through the year deterministically
        t = y + ((m - 0.5) / 12 if m else ((i * 0.618) % 1))
        keys = []
        for a in p.get("author", []):
            if not a.get("family"):
                continue
            fam = fam_of(a)
            k = (fam, canon(fam, _first(a)))
            if k in keys:
                continue
            keys.append(k)
            rec = authors.setdefault(k, dict(name="", spellings=collections.Counter(), papers=[], first=t,
                                             domains=collections.Counter()))
            given = a.get("given", "").strip()
            rec["spellings"][f"{given} {a['family']}".strip()] += 1
            rec["papers"].append(len(papers))
            rec["first"] = min(rec["first"], t)
            rec["domains"][dom] += 1
        papers.append(dict(time=t, year=y, domain=dom, authors=keys, title=p.get("title", ""),
                           doi=(p.get("DOI") or "").lower(), container=p.get("container-title")))
    for rec in authors.values():
        # label: most common spelling, preferring ones with a written-out first name
        rec["name"] = max(rec["spellings"], key=lambda n: (len(re.split(r"[\s.]", n)[0]) > 1,
                                                             rec["spellings"][n], len(n)))
    return authors, papers


def network(A, P, first, last):
    """Papers in [first, last], the weighted co-author graph and each link's first date.
    Link weights are 1/(authors on the paper - 1) so very long author lists don't dominate."""
    P = [p for p in P if first <= p["year"] <= last]
    G = nx.Graph()
    first_link = {}
    for p in P:
        ks = p["authors"]
        w = 1 / max(len(ks) - 1, 1)
        for k in ks:
            G.add_node(k)
        for i, a in enumerate(ks):
            for b in ks[i + 1:]:
                e = tuple(sorted((a, b)))
                G.add_edge(*e, weight=G.edges[e]["weight"] + w if G.has_edge(*e) else w)
                first_link[e] = min(first_link.get(e, p["time"]), p["time"])
    return P, G, first_link


def layout(G, cfg: Config, relayout=False):
    """Node positions for the final network, cached in <cache>/coauthor_layout.json so authors stay
    put as the network grows and between runs. Missing authors trigger a full relayout."""
    path = cfg.cache / "coauthor_layout.json"
    keyname = lambda k: "|".join(k)
    if path.exists() and not relayout:
        saved = json.loads(path.read_text())
        if all(keyname(k) in saved for k in G):
            return {k: np.array(saved[keyname(k)]) for k in G}
    # main connected group: Fruchterman-Reingold, scaled to radius ~1
    comps = sorted(nx.connected_components(G), key=len, reverse=True)
    giant = G.subgraph(comps[0])
    p = nx.spring_layout(giant, weight="weight", k=0.8 / math.sqrt(len(giant)), iterations=500, seed=25)
    xy = np.array(list(p.values()))
    xy = (xy - np.median(xy, 0))
    xy /= np.percentile(np.linalg.norm(xy, axis=1), 98)
    pos = dict(zip(p.keys(), xy))
    # separate groups on a ring around it; the ones that get notes are spaced evenly
    rest = comps[1:]
    n_big = max(1, sum(len(c) >= cfg.note_min_authors for c in rest))
    big_slots = [round(j * len(rest) / n_big) for j in range(n_big)]
    other_slots = [k for k in range(len(rest)) if k not in big_slots]
    slots = big_slots + other_slots
    for j, c in enumerate(rest):
        sub = G.subgraph(c)
        q = nx.spring_layout(sub, weight="weight", seed=25) if len(c) > 1 else {next(iter(c)): np.zeros(2)}
        qxy = np.array(list(q.values()))
        qxy = qxy - qxy.mean(0)
        qxy *= 0.018 * math.sqrt(len(c)) / max(np.abs(qxy).max(), 1e-9)
        ang = 2 * math.pi * (slots[j] + 0.5) / len(rest) + math.pi / 2
        centre = 1.22 * np.array([math.cos(ang), math.sin(ang)])
        pos.update({k: centre + v for k, v in zip(q.keys(), qxy)})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({keyname(k): list(map(float, v)) for k, v in pos.items()}))
    return pos
