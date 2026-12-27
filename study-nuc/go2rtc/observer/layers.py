"""Read-only layer alignment for Creality Print jobs."""
import bisect
import re
from functools import lru_cache
from urllib.parse import quote
from urllib.request import urlopen


@lru_cache(maxsize=1)
def plan(printer, filename, clip):
    # A new job may overwrite a file under the same name.
    if any(part in ("", ".", "..") for part in filename.split("/")):
        raise ValueError("Invalid G-code path")
    with urlopen(printer + "/server/files/gcodes/" + quote(filename), timeout=8) as response:
        code = response.read(64_000_001)
    return parse(code)


def parse(code):
    if len(code) > 64_000_000:
        raise ValueError("Oversized G-code")
    starts, heights = [], []
    for match in re.finditer(rb"^;LAYER_CHANGE\r?\n;(?:Z)?:([0-9.]+)\r?$", code, re.M):
        starts.append(match.start())
        heights.append(float(match[1]))
    if (not starts or len(starts) != code.count(b";LAYER_CHANGE")
            or any(b <= a for a, b in zip(heights, heights[1:]))):
        raise ValueError("Unsupported G-code layer markers")
    return starts, heights


def current(layout, position, z):
    starts, heights = layout
    layer = bisect.bisect_right(starts, position)
    if layer and abs(heights[layer - 1] - z) < 0.09:
        return layer
    return 0
