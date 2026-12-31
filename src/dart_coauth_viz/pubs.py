"""Read the publication list and give each paper a science domain.

Only journal articles and book chapters are used (as on the DART website's Publications page), with
repeated DOIs or titles removed.

Domains come from title + abstract keywords: title hits count 3x, abstract hits 1x, highest score wins
(ties broken by the order of DOMAIN_RULES). A paper whose title uses a methods term is
"Methods, theory & software" unless the title names a non-atmospheric domain.

Hand corrections: a CSV with columns title_match, domain, note.
  title_match  any piece of the title, case ignored; it must match exactly one paper.
  domain       one of the domain names, or "Exclude" to leave the paper out.
"""
from __future__ import annotations

import csv
import json
import pathlib
import re

DOMAIN_RULES = {
    "Space weather": r"ionosph|thermosph|tiegcm|gitm|aether|space weather|geomagnet|electron density|total electron|\btec\b|upper atmosphere|mesosph|solar wind|magnetosph|plasma|solar dynamo|dynamo model|flux.transport",
    "Ocean & sea ice": r"\bocean|sea ice|\bcice\b|\bpop\b|mom6|\broms\b|mitgcm|fesom|sea surface|argo\b|marine|biogeochem|coastal|\bsst\b|tidal|estuar|\bsea\b|submesoscale|eddy|eddies|\benso\b|el ni",
    "Land & hydrology": r"land surface|\bclm\b|soil moisture|snow|hydrolog|wrf-hydro|streamflow|\bnoah\b|carbon cycle|vegetation|leaf area|flood|river|watershed|evapotrans|groundwater|crop|\bsoil|ecosystem|terrestrial",
    "Atmospheric chemistry": r"chem|mopitt|\bco\b fluxes|aerosol|\bozone|carbon monoxide|\bco2\b|air quality|pollut|emission|trace gas|dust|smoke|methane|carbon monitoring",
    "Climate & global atmosphere": r"\bcam\b|community atmosphere|cesm|climate|reanalysis|global model|general circulation|\bgcm|stratosph|middle atmosphere|waccm|monsoon|seasonal|\bmjo\b|madden|\becham|lmdz|am2\b|mpas",
    "Weather & storms": r"\bwrf\b|radar|convect|supercell|tornad|hurricane|tropical cyclone|typhoon|mesoscale|storm|thunderstorm|severe|precipitation|boundary layer|cloud|radiance|radio occultation|\bgps\b|nwp|numerical weather|squall|weather|cyclone|cyclogenesis|predictab|short.range|regional atmospher|limited.area|convection.allowing",
}
METHODS = r"inflation|locali[sz]|ensemble filter|filtering|least squares|hybrid nudging|lorenz|particle|non-gaussian|nongaussian|quantile|rank histogram|sampling error|algorithm|kernel density|monte carlo|curse of dimensionality|scalable|software|research testbed|ensemble size|rank regression|sigma.point|robust formulation|inverse problem|sampling method|parameter estimation|machine learning|neural"
NON_ATMOS = ["Space weather", "Ocean & sea ice", "Land & hydrology", "Atmospheric chemistry"]
STORMS = r"radar|convect|hurricane|tropical cyclone|tornad|supercell|storm|precipitation"
ORDER = list(DOMAIN_RULES) + ["Methods, theory & software", "Unclassified"]
EXCLUDE = "Exclude"


def classify(p: dict) -> str:
    title = p.get("title", "").lower()
    abst = p.get("abstract", "").lower()
    scores = {}
    for d, rx in DOMAIN_RULES.items():
        s = 3 * len(re.findall(rx, title)) + len(re.findall(rx, abst))
        if s:
            scores[d] = s
    if re.search(METHODS, title) and not any(re.search(DOMAIN_RULES[d], title) for d in NON_ATMOS) \
            and not re.search(STORMS, title):
        return "Methods, theory & software"
    if scores:
        return max(scores, key=lambda d: (scores[d], -ORDER.index(d)))
    if re.search(r"kalman|nonlinear|error covariance|observation impact", title):
        return "Methods, theory & software"
    if re.search(r"forecast", abst):
        return "Weather & storms"
    return "Unclassified"


def read_overrides(path, titles, warn=print) -> dict[int, str]:
    """{index into titles: domain} from the overrides CSV (empty if there is none)."""
    out = {}
    if not path or not pathlib.Path(path).exists():
        return out
    low = [t.lower() for t in titles]
    with open(path, newline="", encoding="utf-8") as f:
        for n, r in enumerate(csv.DictReader(f), start=2):
            key = (r.get("title_match") or "").strip().lower()
            dom = (r.get("domain") or "").strip()
            if not key or key.startswith("#"):
                continue
            if dom not in ORDER and dom != EXCLUDE:
                warn(f"overrides line {n}: unknown domain {dom!r}; use one of {ORDER[:-1] + [EXCLUDE]}")
                continue
            hits = [i for i, t in enumerate(low) if key in t]
            if len(hits) != 1:
                warn(f"overrides line {n}: {key[:60]!r} matches {len(hits)} papers (needs exactly 1)")
                continue
            out[hits[0]] = dom
    return out


def _norm_title(t):
    return re.sub(r"[^a-z0-9]", "", re.sub(r"<[^>]+>", "", t.lower()))


def load_pubs(path) -> list[dict]:
    """Journal articles and book chapters with a year, repeated DOIs or titles removed."""
    seen, out = set(), []
    for p in json.loads(pathlib.Path(path).read_text(encoding="utf-8")):
        if not p.get("issued", {}).get("date-parts", [[None]])[0][0]:
            continue
        if p.get("type") not in ("article-journal", "chapter"):
            continue
        keys = {_norm_title(p.get("title", ""))} | ({p["DOI"].lower()} if p.get("DOI") else set())
        if keys & seen:
            continue
        seen |= keys
        out.append(p)
    return out
