"""Command line: dart-coauth-viz <command> PUBS [options]

  fetch   look up author affiliations in OpenAlex (only DOIs not already cached)
  still   PNG of the final network (the last frame of the video)
  video   MP4 animation and the PNG of its last frame
  web     the interactive web page folder
  all     web page, then video + still for each --theme
"""
from __future__ import annotations

import argparse
import sys
import time

from . import openalex
from .config import load_config
from .pubs import load_pubs


def _parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("pubs", nargs="?", help="publication list (dart-publications.json); "
                        "optional if the config file gives pubs")
    common.add_argument("-c", "--config", help="TOML settings file (see example_config.toml)")
    common.add_argument("-o", "--out", dest="out_dir", help="output folder (default ./coauthor_viz)")
    common.add_argument("--cache", dest="cache_dir", help="cache folder for OpenAlex and the layout "
                        "(default <out>/cache)")
    common.add_argument("--first-year", type=int)
    common.add_argument("--last-year", type=int, help="default: latest year in the list, but not past this year")
    common.add_argument("--offline", action="store_true", help="don't contact OpenAlex; use the cache as it is")
    common.add_argument("--relayout", action="store_true", help="recompute node positions from scratch")

    render = argparse.ArgumentParser(add_help=False)
    render.add_argument("--theme", choices=["dark", "light", "both"], default="dark")
    render.add_argument("--counter", choices=["pairs", "links", "both"], default="pairs",
                        help="extra side-panel counts: pairs on 2+ papers, all co-author links, or both")
    render.add_argument("--fps", type=int)
    render.add_argument("--seconds-per-year", type=float)

    fetch_opts = argparse.ArgumentParser(add_help=False)
    fetch_opts.add_argument("--refresh", action="store_true", help="look up every DOI again")

    web_opts = argparse.ArgumentParser(add_help=False)
    web_opts.add_argument("--web-out", help="folder for the page (default <out>/web)")

    # list every option in the top-level -h, each shared option once
    epilog = "".join(_options_text(title, p) for title, p in [
        ("options for every command", common),
        ("still, video and all also take", render),
        ("fetch also takes", fetch_opts),
        ("web also takes", web_opts),
    ])

    ap = argparse.ArgumentParser(prog="dart-coauth-viz", description=__doc__, epilog=epilog,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch", parents=[common, fetch_opts], help="update the OpenAlex affiliation cache")
    sub.add_parser("still", parents=[common, render], help="PNG of the final network")
    sub.add_parser("video", parents=[common, render], help="MP4 animation + PNG of its last frame")
    sub.add_parser("web", parents=[common, web_opts], help="interactive web page folder")
    sub.add_parser("all", parents=[common, render], help="web page, video and still")
    return ap


def _options_text(title, parser):
    fmt = argparse.HelpFormatter(prog="dart-coauth-viz")
    fmt.start_section(title)
    fmt.add_arguments(parser._actions)
    fmt.end_section()
    return fmt.format_help() + "\n"


def main(argv=None):
    a = _parser().parse_args(argv)
    cfg = load_config(a.config, pubs=a.pubs, out_dir=a.out_dir, cache_dir=a.cache_dir,
                      first_year=a.first_year, last_year=a.last_year,
                      fps=getattr(a, "fps", None), seconds_per_year=getattr(a, "seconds_per_year", None))
    if not cfg.pubs:
        sys.exit("give the publication list: dart-coauth-viz %s path/to/dart-publications.json" % a.cmd)
    t0 = time.time()
    log = lambda *m: print(*m, flush=True)

    if a.cmd == "fetch":
        openalex.update_cache(cfg, [p.get("DOI") for p in load_pubs(cfg.pubs)], refresh=a.refresh, log=log)
        return

    from .render import still, video
    from .scene import Scene, load_data
    from .web import export

    data = load_data(cfg, fetch=not a.offline, log=log)
    if a.cmd in ("web", "all"):
        export(data, getattr(a, "web_out", None), relayout=a.relayout, log=log)
        a.relayout = False   # positions are cached now; the scenes below reuse them
    if a.cmd in ("still", "video", "all"):
        themes = ["dark", "light"] if a.theme == "both" else [a.theme]
        for mode in themes:
            scene = Scene(data, mode, relayout=a.relayout, counter=a.counter, log=log)
            a.relayout = False
            if a.cmd in ("video", "all"):
                video(scene, mode, log=log)
            still(scene, mode, log=log)
    log(f"done in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
