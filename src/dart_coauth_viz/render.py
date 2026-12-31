"""The video (MP4, via ffmpeg) and the still of its last frame (PNG)."""
from __future__ import annotations

import math
import pathlib
import shutil
import subprocess

import matplotlib.pyplot as plt

from .scene import Data, Scene


def _fonts(cfg):
    plt.rcParams["font.family"] = cfg.font_family


def _name(scene: Scene, mode, ext):
    return scene.cfg.out_dir / f"coauthor_network_{mode}_{scene.counter}.{ext}"


def still(scene: Scene, mode="dark", path=None, log=print) -> pathlib.Path:
    """The last frame of the video: the whole network, with the group callout and notes."""
    _fonts(scene.cfg)
    path = pathlib.Path(path or _name(scene, mode, "png"))
    path.parent.mkdir(parents=True, exist_ok=True)
    scene.view = None
    fig = scene.draw(scene.last + 4)   # the end of the final hold
    fig.savefig(path, facecolor=scene.t["surface"])
    plt.close(fig)
    log(f"wrote {path}")
    return path


def video(scene: Scene, mode="dark", path=None, log=print) -> pathlib.Path:
    """The network growing year by year, then a hold on the whole network with the group notes."""
    cfg = scene.cfg
    ffmpeg = shutil.which(cfg.ffmpeg)
    if not ffmpeg:
        raise RuntimeError(f"ffmpeg not found ({cfg.ffmpeg!r}); install it or set ffmpeg = \"/path/to/ffmpeg\"")
    _fonts(cfg)
    path = pathlib.Path(path or _name(scene, mode, "mp4"))
    path.parent.mkdir(parents=True, exist_ok=True)
    fps, W, H, DPI = cfg.fps, cfg.width, cfg.height, cfg.dpi
    start, end = scene.first, scene.last + 0.999
    n_grow = int((end - start) * cfg.seconds_per_year * fps)
    n_hold = int(cfg.hold_seconds * fps)
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba",
           "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-crf", "18", "-preset", "slow", "-movflags", "+faststart", str(path)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    fig = plt.figure(figsize=(W / DPI, H / DPI), dpi=DPI, facecolor=scene.t["surface"])
    ease = lambda sec: 1 - math.exp(-1 / (sec * fps))
    smooth = (ease(0.8), ease(0.15))  # zoom in over ~0.8 s, zoom out over ~0.15 s
    scene.view = None
    try:
        for f in range(n_grow + n_hold):
            # hold: time keeps running past last + 1 so the camera pulls back and the notes fade in
            now = start + (end - start) * f / n_grow if f < n_grow else scene.last + 1.01 + (f - n_grow) / fps
            scene.draw(now, fig, smooth)
            fig.canvas.draw()
            ff.stdin.write(fig.canvas.buffer_rgba().tobytes())
            if f % (fps * 5) == 0:
                log(f"  frame {f}/{n_grow + n_hold}  {now:.1f}")
    finally:
        ff.stdin.close()
        ff.wait()
        plt.close(fig)
    if ff.returncode:
        raise RuntimeError(f"ffmpeg failed with exit code {ff.returncode}")
    log(f"wrote {path} ({(n_grow + n_hold) / fps:.1f} s)")
    return path


def video_and_still(data: Data, mode="dark", counter="pairs", relayout=False, log=print):
    scene = Scene(data, mode, relayout=relayout, counter=counter, log=log)
    return video(scene, mode, log=log), still(scene, mode, log=log)
