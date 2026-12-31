"""Settings for the co-author visualizations.

Every setting has a default that reproduces the DART AMS 2027 versions. Change any of them in a TOML
file passed with --config (see example_config.toml at the top of the repository), or by building a
Config in Python.
"""
from __future__ import annotations

import dataclasses
import datetime
import pathlib
import tomllib
from dataclasses import dataclass, field

PACKAGE_DATA = pathlib.Path(__file__).parent / "data"

# Science domains, stacked bottom -> top in the legend: (name, dark-theme color, light-theme color).
# The colors were checked for colorblind and normal-vision separation on #212121 and #ffffff.
DOMAINS = [
    ("Land & hydrology",            "#0aac23", "#008a17"),
    ("Ocean & sea ice",             "#00a888", "#00b894"),
    ("Methods, theory & software",  "#d28e05", "#f2a600"),
    ("Weather & storms",            "#338ced", "#257de0"),
    ("Atmospheric chemistry",       "#e24d8b", "#ee7fac"),
    ("Climate & global atmosphere", "#e76624", "#f47230"),
    ("Space weather",               "#9887ef", "#6a4ce2"),
]

THEMES = {
    "dark":  dict(surface="#212121", ink="#efefef", ink2="#9c9c9c", rule="#474747"),
    "light": dict(surface="#ffffff", ink="#191919", ink2="#666666", rule="#c2c2c2"),
}
ACCENT = "#fbb315"

# OpenAlex institution name -> label. Anything not here is shortened by the rules in affiliations.short().
SHORT_NAMES = {
    "NSF National Center for Atmospheric Research": "NSF NCAR",
    "National Center for Atmospheric Research": "NSF NCAR",
    "University at Albany, State University of New York": "University at Albany",
    "Pennsylvania State University": "Penn State",
    "NOAA National Severe Storms Laboratory": "NOAA NSSL",
    "University of Oklahoma": "Univ. of Oklahoma",
    "University Corporation for Atmospheric Research": "NSF NCAR",
    "NOAA Geophysical Fluid Dynamics Laboratory": "NOAA GFDL",
    "Cooperative Institute for Mesoscale Meteorological Studies": "CIMMS (OU)",
    "Cooperative Institute for Severe and High-Impact Weather Research and Operations": "CIWRO (OU)",
    "United States Naval Research Laboratory": "US Naval Research Lab",
    "State University of New York": "SUNY",
    "University of Colorado Boulder": "CU Boulder",
    "Cooperative Institute for Research in Environmental Sciences": "CIRES",
    "National Oceanic and Atmospheric Administration": "NOAA",
    "Massachusetts Institute of Technology": "MIT",
    "Colorado State University": "Colorado State",
    "Texas A&M University": "Texas A&M",
    "King Abdullah University of Science and Technology": "KAUST",
    "National Laboratory of the Rockies": "NREL",   # OpenAlex uses the 2025 name; papers print NREL
    "Science Applications International Corporation": "SAIC",
    "Deutsches Zentrum für Luft- und Raumfahrt e. V. (DLR)": "DLR (German Aerospace Center)",
}


def _key(s: str) -> tuple[str, str]:
    """'anderson|jeffrey' -> ('anderson', 'jeffrey'): an author key as merged by graph.build()."""
    fam, _, first = s.partition("|")
    return (fam.strip().lower(), first.strip().lower())


@dataclass
class Config:
    # ---- input ----
    pubs: pathlib.Path | None = None                 # dart-publications.json (CSL-JSON)
    domain_overrides: pathlib.Path | None = PACKAGE_DATA / "domain_overrides.csv"
    first_year: int | None = None                    # default: earliest year in the list
    last_year: int | None = None                     # default: latest year, but not past this year
    # ---- output ----
    out_dir: pathlib.Path = pathlib.Path("coauthor_viz")
    cache_dir: pathlib.Path | None = None            # default: <out_dir>/cache
    # ---- people and institutions ----
    # Always labelled. Key "surname|first name" as merged (lower case, accents dropped); value = shown name.
    team: dict[tuple[str, str], str] = field(default_factory=lambda: {
        ("elgharamti", "mohamad"): "Moha Gharamti",
        ("raczka", "brett"): "Brett Raczka",
        ("anderson", "jeffrey"): "Jeffrey L. Anderson",
    })
    n_labels: int = 12                               # also label this many of the most-published authors
    surname_aliases: dict[str, str] = field(default_factory=lambda: {"gharamti": "elgharamti"})
    # Fixed affiliation for an author, whatever OpenAlex says
    affiliation_override: dict[tuple[str, str], str] = field(default_factory=lambda: {
        ("anderson", "jeffrey"): "NSF NCAR",          # OpenAlex has NOAA GFDL / Princeton on the 2001-03 papers
    })
    short_names: dict[str, str] = field(default_factory=lambda: dict(SHORT_NAMES))
    generic_orgs: set[str] = field(default_factory=lambda: {"NOAA", "SUNY"})  # dropped when something more specific is listed
    org_skip: set[str] = field(default_factory=set)  # organizations never shown (short name)
    affiliation_window: float = 3.0                  # years: a label changes on a clear majority in this window
    # ---- separate groups (end of the video) ----
    callout_title: str | None = "Ocean & ENSO prediction with CESM"   # largest separate group; None = from its first paper
    note_min_authors: int = 6
    group_topics: dict[str, str] = field(default_factory=lambda: {
        "Transition of Research to Operations for the Hurricane": "HWRF research to operations",
        "Interferometric Synthetic Aperture Radar": "InSAR seasonal snow monitoring",
        "inversion system using WRF-Chem": "WRF-Chem CO\u2082 and CH\u2084 inversions",
        "net ecosystem exchange": "Global net ecosystem exchange",
        "SO2 TROPOMI": "TROPOMI SO\u2082 over Europe",
        "closure parameters": "Climate model closure parameters",
        "SABER and MLS": "SABER/MLS temperatures",
        "QuickOSSE": "Severe-weather quick OSSEs",
    })
    # ---- video ----
    width: int = 1920
    height: int = 1080
    dpi: int = 120
    fps: int = 30
    seconds_per_year: float = 1.2
    hold_seconds: float = 7.0
    org_life: float = 1.0          # years a new-organization label stays on the map
    org_feed: int = 5              # lines in the side panel's "New organizations" list
    org_max_on_map: int = 10       # new-organization labels on the map at once
    font_family: list[str] = field(default_factory=lambda: ["Helvetica Neue", "Helvetica", "Arial", "sans-serif"])
    ffmpeg: str = "ffmpeg"
    title: str = "DART co-authors"
    source_note: str = "Source: DART publication list. Name variants merged."
    # ---- OpenAlex ----
    openalex_user_agent: str = "dart-coauth-viz/1.0"

    @property
    def cache(self) -> pathlib.Path:
        return self.cache_dir or self.out_dir / "cache"

    def years(self, papers_years) -> tuple[int, int]:
        ys = sorted(papers_years)
        first = self.first_year or ys[0]
        last = self.last_year or min(ys[-1], datetime.date.today().year)
        return first, last


_PATHS = {"pubs", "domain_overrides", "out_dir", "cache_dir"}
_KEYED = {"team", "affiliation_override"}
_SETS = {"generic_orgs", "org_skip"}


def load_config(path: str | pathlib.Path | None = None, **overrides) -> Config:
    """Config from defaults, then the TOML file (if any), then keyword overrides (None ignored).
    Relative paths in the file are relative to the file."""
    cfg = Config()
    values = {}
    base = pathlib.Path.cwd()
    if path:
        path = pathlib.Path(path)
        base = path.parent
        values = tomllib.loads(path.read_text())
    values.update({k: v for k, v in overrides.items() if v is not None})
    names = {f.name for f in dataclasses.fields(Config)}
    for k, v in values.items():
        if k not in names:
            raise ValueError(f"unknown setting {k!r} in {path or 'arguments'}")
        if k in _PATHS and v == "":
            v = None                                   # e.g. domain_overrides = "" turns them off
        elif k in _PATHS:
            v = pathlib.Path(v)
            if not v.is_absolute() and k in overrides and overrides[k] is not None:
                v = pathlib.Path.cwd() / v
            elif not v.is_absolute():
                v = base / v
        elif k in _KEYED:
            v = {_key(a) if isinstance(a, str) else a: b for a, b in v.items()}
        elif k in _SETS:
            v = set(v)
        elif k == "short_names":
            v = {**SHORT_NAMES, **v}
        setattr(cfg, k, v)
    return cfg
