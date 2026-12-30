"""Bounded, presentation-only overlay tracks for short registered demo MP4s."""
import hashlib
import json
import math
import os
import threading
import time
from pathlib import Path
from secrets import token_hex

from .paths import ROOT


class DemoPlayback:
    MAX_FRAMES = 1800
    MAX_BYTES = 8 * 1024 * 1024

    @classmethod
    def open(cls, config, root, info):
        if config.get("source_type") != "file" or not config.get("is_demo_footage"):
            return None
        try:
            path = Path(info["uri"]).resolve(strict=True)
            count, fps = int(info["frame_count"]), float(info["fps"])
            if (not path.is_relative_to((Path(root)/"demo_videos").resolve())
                    or path.suffix.lower() != ".mp4" or not 0 < count <= cls.MAX_FRAMES
                    or not 0 < fps <= 120 or count/fps > 60):
                return None
            return cls(path, count, fps)
        except (OSError, KeyError, TypeError, ValueError, OverflowError):
            return None

    def __init__(self, path, count, fps):
        self.path, self.count, self.fps = path, count, fps
        self.identity = self.signature()
        self.wall = path
        cache = ROOT/"outputs"/"video_playback"/"wall"
        if cache.is_dir():
            with path.open("rb") as source:
                key = hashlib.file_digest(source, "sha256").hexdigest()
            rendition = cache/(key+".mp4")
            if rendition.is_file() and not rendition.is_symlink():
                self.wall = rendition
        self.reset()

    def signature(self):
        stat = os.stat(self.path)
        return stat.st_size, stat.st_mtime_ns

    def reset(self):
        self.token = token_hex(10)
        self.frames = []
        self.size = 0
        self.revision = None
        self.overflow = False
        self.changed = threading.Event()

    def record(self, index, pts, overlay):
        # Only publish a contiguous, verified media clock. Never combine
        # partial passes or revisions. Keep raw frames and alert patches out.
        if not overlay or self.overflow or index is None:
            return
        revision = overlay["zone_revision"]
        if self.revision != revision or (index == 0 and len(self.frames) < self.count):
            if self.frames or self.revision is not None:
                self.reset()
            self.revision = revision
        if (len(self.frames) == self.count or index != len(self.frames)
                or not math.isfinite(pts) or abs(pts*self.fps-index) > .1):
            return
        row = {k:overlay.get(k,[]) for k in ("persons","vehicles","garbage","banners")}
        alert = overlay.get("demo_alert")
        if alert:
            row["alert"] = {k:alert.get(k) for k in ("actor_bbox","bbox","subtype","confidence")}
        data = json.dumps(row, separators=(",",":"), allow_nan=False).encode()
        if self.size + len(data) > self.MAX_BYTES:
            self.frames.clear()
            self.size = 0
            self.overflow = True
            return
        self.frames.append(data)
        self.size += len(data)
        self.changed.set()

    def updates(self, pipe, token, revision, cursor, lifetime=12):
        """Follow the bounded pass. Reauthenticate periodically, without holding the worker lock over I/O."""
        deadline = time.monotonic()+lifetime
        while time.monotonic() < deadline:
            with pipe._lock:
                if (pipe.playback is not self or self.token != token or self.overflow
                        or self.revision not in (None,revision) or cursor > len(self.frames)):
                    return
                batch = self.frames[cursor:cursor+60]
                changed = self.changed
                if not batch:
                    changed.clear()
            if batch:
                yield b'{"from":%d,"frames":[' % cursor + b','.join(batch) + b']}\n'
                cursor += len(batch)
            if cursor >= self.count:
                return
            if not batch:
                changed.wait(.5)

    def status(self, revision):
        if self.overflow:
            return None
        try:
            if self.signature() != self.identity:
                return None
        except OSError:
            return None
        valid = self.revision == revision
        return dict(token=self.token, fps=self.fps, count=self.count,
                    completed=len(self.frames) if valid else 0,
                    ready=valid and len(self.frames)==self.count)

