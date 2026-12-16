"""A public motorway clip with calibrations taken from its lane markings.

The clip is Roboflow's `vehicles.mp4`. We download it and do not redistribute it.
Distances come from the standard motorway lane line (6 m line, 12 m gap) and
3.75 m lanes, not from a tape measure, so these speeds are a demonstration.
"""

from __future__ import annotations

import hashlib
import shutil
import urllib.request
from pathlib import Path

URL = "https://media.roboflow.com/supervision/video-examples/vehicles.mp4"
MD5 = "8155ff4e4de08cfa25f39de96483f918"
FILENAME = "sample-motorway.mp4"
SITES = [
    dict(
        name="Sample clip, right carriageway", road="Sample motorway (not India)", km=0,
        limit_kmh=130, heavy_limit_kmh=80, direction="away", width_m=7.5, length_m=144,
        points=[[2439.1, 1576], [3437.6, 1576], [2347.0, 914], [1951.6, 914]],
    ),
    dict(
        name="Sample clip, left carriageway", road="Sample motorway (not India)", km=0,
        limit_kmh=130, heavy_limit_kmh=80, direction="towards", width_m=7.5, length_m=108,
        points=[[671.8, 1594], [1713.4, 1594], [1688.5, 999], [1212.0, 999]],
    ),
]


def download(target: Path) -> Path:
    if target.exists():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    with urllib.request.urlopen(URL, timeout=60) as response, part.open("wb") as out:
        shutil.copyfileobj(response, out)
    if hashlib.md5(part.read_bytes()).hexdigest() != MD5:
        part.unlink()
        raise RuntimeError("The sample clip has changed at its source, so it was not used.")
    part.rename(target)
    return target
