"""Co-author network visualizations of a DART-style publication list (CSL-JSON):
an MP4 animation, a PNG of its last frame, and an interactive web page.

    from dart_coauth_viz import load_config, load_data, Scene, video, still, export_web
    cfg = load_config(pubs="dart-publications.json", out_dir="out")
    data = load_data(cfg)                       # reads the list, fetches affiliations from OpenAlex
    scene = Scene(data, "dark")
    video(scene); still(scene)                  # out/coauthor_network_dark_pairs.{mp4,png}
    export_web(data)                            # out/web/

Or from the command line: dart-coauth-viz --help
"""
from .config import Config, load_config
from .render import still, video
from .scene import Data, Scene, load_data
from .web import export as export_web

__all__ = ["Config", "load_config", "Data", "Scene", "load_data", "still", "video", "export_web"]
__version__ = "1.0.0"
