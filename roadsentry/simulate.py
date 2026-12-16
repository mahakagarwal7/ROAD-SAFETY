"""Simulated district data, so the district screen can be shown before a real pilot.

Nothing here was measured. Every site is stored with simulated = 1 and every
screen that shows it says so.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import numpy as np

from .db import Database, insert
from .rules import limit_for

ROAD = "Demo corridor (simulated)"
LIMIT, HEAVY_LIMIT = 80.0, 60.0
MINUTES = 15
WEEK_START = datetime(2026, 12, 7)  # a Monday
WEEKS = 2
# In the second week a van works on km 30 to 35, the worst stretch in the first week.
VAN = dict(km_from=30, started_at=datetime(2026, 12, 14), slows_by=6,
           note="Simulated: one speed van on this stretch from Monday 14 December")
# km, latitude, longitude, how far typical speed sits from the limit
PLACES = [
    (2, 20.245, 85.760, -14), (7, 20.215, 85.705, -8), (12, 20.188, 85.655, -2),
    (17, 20.155, 85.600, 3), (22, 20.110, 85.560, -6), (27, 20.065, 85.520, 1),
    (32, 20.020, 85.478, 7), (37, 19.975, 85.435, -4),
]
MIX = (["car", "motorcycle", "truck", "bus"], [0.38, 0.40, 0.16, 0.06])


def load(db: Database) -> None:
    rng = np.random.default_rng(2027)
    with db.connect() as c:
        c.execute("DELETE FROM sites WHERE simulated = 1")
        for km, lat, lon, offset in PLACES:
            site = insert(
                c, "sites", name=f"Simulated camera, km {km}", road=ROAD, km=km, lat=lat, lon=lon,
                limit_kmh=LIMIT, heavy_limit_kmh=HEAVY_LIMIT, direction="both", points=json.dumps([]),
                width_m=7, length_m=30, frame_width=1280, frame_height=720, simulated=1,
            )
            for day in range(7 * WEEKS):
                for hour in range(6, 24, 2):
                    evening = hour in (18, 20)
                    flow = {6: 35, 8: 75, 16: 70, 18: 80, 20: 45, 22: 18}.get(hour, 50)
                    count = int(rng.poisson(flow * (1.15 if day % 7 in (3, 4) else 1.0)))
                    start = WEEK_START + timedelta(days=day, hours=hour, minutes=20)
                    job = insert(
                        c, "jobs", site_id=site, recorded_at=start.isoformat(),
                        status="done", progress=1, duration_s=MINUTES * 60,
                    )
                    shift = offset + (5 if evening else 0) + (3 if day % 7 in (3, 4) else 0)
                    if start >= VAN["started_at"] and km // 5 * 5 == VAN["km_from"]:
                        shift -= VAN["slows_by"]
                    rows = []
                    for n in range(count):
                        label = str(rng.choice(MIX[0], p=MIX[1]))
                        limit = limit_for(label, LIMIT, HEAVY_LIMIT)
                        speed = float(np.clip(rng.normal(limit - 8 + shift, 10), 15, 150))
                        margin = 0.07 * speed
                        at = start + timedelta(seconds=float(rng.uniform(0, MINUTES * 60)))
                        rows.append((job, n, label, at.isoformat(timespec="seconds"), speed,
                                     speed * 1.03, margin, limit, int(speed - margin > limit)))
                    c.executemany(
                        "INSERT INTO passages (job_id, track_id, label, at, speed_kmh, peak_kmh,"
                        " margin_kmh, limit_kmh, over) VALUES (?,?,?,?,?,?,?,?,?)", rows)
        c.execute("DELETE FROM actions WHERE simulated = 1")
        insert(c, "actions", road=ROAD, km_from=VAN["km_from"],
               started_at=VAN["started_at"].isoformat(), note=VAN["note"], simulated=1)


def clear(db: Database) -> None:
    with db.connect() as c:
        c.execute("DELETE FROM sites WHERE simulated = 1")
        c.execute("DELETE FROM actions WHERE simulated = 1")
