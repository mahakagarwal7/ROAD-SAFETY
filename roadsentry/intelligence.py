"""From measured speeds to the question an SP asks: where should the van go?"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

import numpy as np

from .db import Database

SEGMENT_KM = 5
SLOT_HOURS = 2
MIN_VEHICLES = 30
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def risk_weight(speed: float, limit: float) -> float:
    """Extra fatal-crash risk from driving above the limit.

    Nilsson's power model: fatal crashes change with about the fourth power of
    speed. A vehicle at the limit adds 0; one at 1.2 times the limit adds 1.07.
    """
    return max(0.0, (speed / limit) ** 4 - 1)


def slot_start(moment: datetime) -> datetime:
    return moment.replace(hour=moment.hour // SLOT_HOURS * SLOT_HOURS, minute=0, second=0, microsecond=0)


def covered_hours(spans: list[tuple[datetime, datetime]]) -> float:
    """Length of time covered by at least one span. Overlaps count once."""
    total, end = 0.0, datetime.min
    for a, b in sorted(spans):
        if b > end:
            total += (b - max(a, end)).total_seconds()
            end = b
    return total / 3600


def slots(db: Database, include_simulated: bool = True) -> list[dict]:
    """One row per road segment, weekday and two-hour slot that has any footage."""
    found = db.rows(
        """SELECT j.id, j.site_id, j.recorded_at, j.duration_s, s.road, s.km, s.lat, s.lon,
                  s.limit_kmh, s.simulated, v.sha256
           FROM jobs j JOIN sites s ON s.id = j.site_id LEFT JOIN videos v ON v.id = j.video_id
           WHERE j.status = 'done' AND (? OR s.simulated = 0) ORDER BY j.id""",
        int(include_simulated),
    )
    # The same file measured again at the same place replaces the earlier result.
    jobs = {(j["site_id"], j["sha256"] or j["id"]): j for j in found}
    jobs = {j["id"]: j for j in jobs.values()}

    groups: dict[tuple, dict] = defaultdict(
        lambda: {"jobs": {}, "seen": [], "spans": defaultdict(list)}
    )

    def group(j: dict, start: datetime) -> dict:
        segment = int(j["km"] // SEGMENT_KM) * SEGMENT_KM
        # Simulated and measured data never share a row.
        g = groups[(j["road"], segment, start.weekday(), start.hour, j["simulated"])]
        g["jobs"][j["id"]] = j
        return g

    for j in jobs.values():
        begin = datetime.fromisoformat(j["recorded_at"])
        end = begin + timedelta(seconds=j["duration_s"])
        start = slot_start(begin)
        while start < end:
            after = start + timedelta(hours=SLOT_HOURS)
            group(j, start)["spans"][j["km"]].append((max(begin, start), min(end, after)))
            start = after
    for p in db.rows("SELECT job_id, at, speed_kmh, limit_kmh, over FROM passages"):
        if p["job_id"] in jobs:
            group(jobs[p["job_id"]], slot_start(datetime.fromisoformat(p["at"])))["seen"].append(p)

    out = []
    for (road, segment, weekday, hour, simulated), g in groups.items():
        members, seen = list(g["jobs"].values()), g["seen"]
        # Both carriageways of one place share its time. Different places add up, so the
        # rates below are the average for one place in the segment.
        hours = sum(covered_hours(spans) for spans in g["spans"].values())
        enough = len(seen) >= MIN_VEHICLES and hours > 0
        speeds = [p["speed_kmh"] for p in seen]
        over = sum(p["over"] for p in seen)
        located = [j for j in members if j["lat"] is not None and j["lon"] is not None]
        out.append(
            {
                "road": road,
                "km_from": segment,
                "km_to": segment + SEGMENT_KM,
                "day": DAYS[weekday],
                "weekday": weekday,
                "hour_from": hour,
                "hour_to": hour + SLOT_HOURS,
                "lat": float(np.mean([j["lat"] for j in located])) if located else None,
                "lon": float(np.mean([j["lon"] for j in located])) if located else None,
                "limit_kmh": min(j["limit_kmh"] for j in members),
                "vehicles": len(seen),
                "observed_hours": round(hours, 3),
                "enough_data": enough,
                "simulated": bool(simulated),
                "p85_kmh": round(float(np.percentile(speeds, 85)), 1) if enough else None,
                "share_over": round(over / len(seen), 3) if enough else None,
                "over_per_hour": round(over / hours, 1) if enough else None,
                "risk_per_hour": round(
                    sum(risk_weight(p["speed_kmh"], p["limit_kmh"]) for p in seen if p["over"])
                    / hours, 2,
                ) if enough else None,
            }
        )
    out.sort(key=lambda r: (r["road"], r["km_from"], r["weekday"], r["hour_from"]))
    return out


def deployments(rows: list[dict], count: int = 5) -> list[dict]:
    """The best slot of each segment, highest extra risk first."""
    best: dict[tuple, dict] = {}
    for r in rows:
        if not r["enough_data"] or r["risk_per_hour"] <= 0:
            continue
        key = (r["road"], r["km_from"], r["simulated"])
        if key not in best or r["risk_per_hour"] > best[key]["risk_per_hour"]:
            best[key] = r
    return sorted(best.values(), key=lambda r: -r["risk_per_hour"])[:count]
