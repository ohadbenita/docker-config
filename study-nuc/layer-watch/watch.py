"""Read-only study camera experiment. All measurements are in image pixels."""
import bisect
import io
import json
import math
import re
import time
from collections import deque
from pathlib import Path
from statistics import median
from urllib.parse import quote
from urllib.request import urlopen

import av
import numpy as np

DATA = Path("/data")
PRINTER = "http://creality.home.arpa:7125"
MARK = re.compile(rb"^;LAYER_CHANGE\r?\n;:([0-9.]+)\r?$", re.M)


class Plan:
    def __init__(self, code):
        self.code = code
        self.starts, self.heights = [], []
        for match in MARK.finditer(code):
            self.starts.append(match.start())
            self.heights.append(float(match[1]))
        if not self.starts or any(b <= a for a, b in zip(self.heights, self.heights[1:])):
            raise ValueError("unsupported layer markers")
        self.starts.append(len(code))

    def layer(self, offset, z):
        i = bisect.bisect_right(self.starts, offset) - 1
        if 0 <= i < len(self.heights) and abs(self.heights[i] - z) < 0.09:
            return i + 1
        return None

    def walls(self, layer):
        # Long Y-parallel outer walls slide along their own line on this bed.
        # Require the same commanded X and overlapping Y range between layers.
        block = self.code[self.starts[layer - 1]:self.starts[layer]]
        wall = False
        last = {}
        spans = set()
        for line in block.splitlines():
            if line.startswith(b";TYPE:"):
                wall = line.strip() == b";TYPE:Outer wall"
            if not line.startswith((b"G0 ", b"G1 ", b"G2 ", b"G3 ")):
                continue
            move = {k: float(v) for k, v in re.findall(rb"([XYE])([-0-9.]+)", line.split(b";")[0])}
            pos = {axis: move.get(axis, last.get(axis)) for axis in (b"X", b"Y")}
            if (wall and line.startswith(b"G1 ") and move.get(b"E", 0) > 0
                    and last.get(b"X") == pos[b"X"] and pos[b"X"] is not None
                    and last.get(b"Y") is not None):
                lo, hi = sorted((last[b"Y"], pos[b"Y"]))
                if hi - lo >= 45:
                    spans.add((round(pos[b"X"], 1), math.ceil(lo / 10), math.floor(hi / 10)))
            last = pos
        return spans


# Empirical curvature of the near, light-on-dark top edge on the study gantry.
X = np.arange(60, 451, 4)
ARC = np.rint(np.polyval([-0.0003814, 0.44, 367.2], X)).astype(int)
SHIFTS = np.arange(-60, 41)
ROWS = ARC + SHIFTS[:, None]


def edge(image):
    below = image[ROWS + 5, X].astype(np.int16)
    above = image[ROWS - 5, X]
    contrast = below - above
    # A fan or a small highlight must not count as an extended material edge.
    hits = (contrast >= 65) & (below >= 120) & (above <= 115)
    support = hits.sum(axis=1)
    best = int(np.argmax(support))
    count = int(support[best])
    if count < 55 or not -55 < SHIFTS[best] < 35 or support[abs(SHIFTS - SHIFTS[best]) > 12].max() > count * .65:
        return None, count
    close = support >= .90 * count
    return float(np.median(SHIFTS[close])), count


def thickness(image):
    x = np.arange(280, 430, 3)
    y = np.arange(165, 425)[:, None] - np.rint(.25 * (x - 255)).astype(int)
    pixels = image[y, x].astype(np.int16)
    rise = pixels[5:] - pixels[:-5]
    # Paired sloping transitions at the top and bottom of a bright front wall.
    rows = np.arange(len(rise))
    candidates = np.where((rows >= 180) & (rows <= 225), (-rise > 35).sum(1), 0)
    bottom = int(np.argmax(candidates))
    if candidates[bottom] < 30:
        return None
    ups = np.where((rows < bottom - 10) & (rows > bottom - 175), (rise > 35).sum(1), 0)
    top = int(np.argmax(ups))
    if ups[top] < 30 or np.median(pixels[top+5:bottom]) < 125:
        return None
    return bottom - top


def second_view():
    # Independent diagnostic only. C920 is fixed, so measure the apparent wall
    # height between two edges rather than reusing the gantry calibration.
    try:
        with urlopen("http://c920:1984/api/frame.mp4?src=c920", timeout=3) as r:
            data = r.read(2_000_000)
        with av.open(io.BytesIO(data), format="mp4") as stream:
            frame = next(stream.decode(video=0)).reformat(width=960, height=540, format="gray")
            return dict(c920_height_px=thickness(frame.to_ndarray()))
    except (OSError, ValueError, StopIteration, av.FFmpegError):
        return dict(c920_error=True)


class Trend:
    def __init__(self):
        self.history = deque(maxlen=12)
        self.samples = deque(maxlen=40)
        self.layer = None
        self.walls = set()

    def observe(self, layer, walls, value):
        if layer != self.layer:
            if self.layer is None or layer != self.layer + 1 or not walls.intersection(self.walls):
                self.history.clear()
            elif len(self.samples) >= 2:
                self.history.append((self.layer, median(self.samples)))
            self.layer, self.walls = layer, walls
            self.samples.clear()
        if not walls:
            return dict(state="unsupported_geometry")
        if value is None:
            return dict(state="unclear")
        self.samples.append(value)
        prior = [(i, v) for i, v in self.history if layer - i <= 12]
        if len(prior) < 5 or len(self.samples) < 2:
            return dict(state="collecting")
        reference = median(v for _, v in prior[:-1])
        previous_layer, previous = prior[-1]
        delta = median(self.samples) - reference
        persistent = previous_layer == layer - 1 and previous - reference >= 8
        suspect = persistent and delta >= 10
        return dict(state="possible_lag" if suspect else "tracking", delta_px=delta,
                    reference_px=reference, layers_used=len(prior))


def fetch(path, limit):
    with urlopen(PRINTER + path, timeout=8) as response:
        body = response.read(limit + 1)
    if len(body) > limit:
        raise ValueError("size limit")
    return body


def gcode_path(filename):
    if any(part in ("", "..", ".") for part in filename.split("/")):
        raise ValueError("invalid filename")
    return "/server/files/gcodes/" + quote(filename)


class Watch:
    def __init__(self):
        self.job = self.frame = self.plan = None
        self.trend = Trend()

    def poll(self):
        active = DATA / "active.json"
        if not active.exists():
            if self.job:
                self.__init__()
            return dict(state="idle")
        meta = json.loads(active.read_bytes())
        clip, name = meta["id"], meta["filename"]
        if not re.fullmatch(r"\d{8}T\d{6}Z(?:-partial)?", clip):
            raise ValueError("invalid clip")
        if meta.get("recording_paused"):
            return dict(state="recording_paused")
        if self.job != (clip, name):
            self.__init__()
            try:
                self.plan = Plan(fetch(gcode_path(name), 32_000_000))
            except ValueError:
                # Do not repeatedly download oversized or unsupported jobs.
                self.plan = None
            self.job = (clip, name)
        if self.plan is None:
            return dict(state="unsupported_plan")
        latest = max((DATA / clip).glob("[0-9]*.mp4"), default=None)
        if latest is None or latest == self.frame:
            return dict(state="waiting")
        age = time.time() - int(latest.stem) / 1e9
        if not 0 <= age <= 5:
            return dict(state="waiting")
        status = json.loads(fetch("/printer/objects/query?print_stats&virtual_sdcard=file_position"
                                  "&motion_report=live_position", 65536))["result"]["status"]
        stats = status["print_stats"]
        if stats["filename"] != name or stats["state"] != "printing":
            return dict(state="inactive")
        offset = status["virtual_sdcard"]["file_position"]
        z = status["motion_report"]["live_position"][2]
        layer = self.plan.layer(offset, z)
        result = dict(clip=clip, frame=latest.stem, position=offset, z=round(z, 3), layer=layer)
        if not layer:
            self.frame = latest
            return dict(result, state="unaligned")
        walls = self.trend.walls if layer == self.trend.layer else self.plan.walls(layer)
        with av.open(str(latest), format="mp4") as stream:
            gray = next(stream.decode(video=0)).reformat(width=960, height=540, format="gray")
            value, support = edge(gray.to_ndarray())
        self.frame = latest
        return dict(result, edge_px=value, support=support, **second_view(),
                    **self.trend.observe(layer, walls, value))


def run():
    watcher = Watch()
    previous = None
    while True:
        try:
            result = watcher.poll()
        except Exception as exc:
            result = dict(state="error", reason=type(exc).__name__)
        if result["state"] != "waiting" and (result != previous or "frame" in result):
            print(json.dumps(dict(ts=int(time.time()), **result)), flush=True)
            previous = result
        Path("/tmp/pulse").touch()
        time.sleep(30 if result["state"] == "error" else 3)


if __name__ == "__main__":
    run()
