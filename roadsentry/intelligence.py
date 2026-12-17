"""From measured speeds to the question an SP asks: where should the van go?"""

from __future__ import annotations

import math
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


# --- Before and after ---------------------------------------------------------------
#
# Did speeding drop where police sent a van? We compare the share of vehicles over the
# limit on that 5 km stretch before and after the van started. Only hours of the day
# filmed in both periods count, so a morning before and an evening after are never
# compared. The rest of the same road, over the same hours, shows what changed anyway
# (weather, festivals, a new speed breaker), and that change is taken away.

def segment_of(km: float) -> int:
    return int(km // SEGMENT_KM) * SEGMENT_KM


def _empty() -> dict:
    return {"over": 0, "speeds": [], "spans": defaultdict(list)}


def _summary(g: dict) -> dict:
    n = len(g["speeds"])
    hours = sum(covered_hours(spans) for spans in g["spans"].values())
    enough = n >= MIN_VEHICLES and hours > 0
    return {
        "vehicles": n,
        "observed_hours": round(hours, 2),
        "enough_data": enough,
        "share_over": round(g["over"] / n, 3) if n else None,
        "p85_kmh": round(float(np.percentile(g["speeds"], 85)), 1) if n else None,
        "over_per_hour": round(g["over"] / hours, 1) if hours else None,
    }


def two_share_p(over1: int, n1: int, over2: int, n2: int) -> float:
    """Two-sided p-value that two shares differ only by chance (normal approximation)."""
    if not n1 or not n2:
        return 1.0
    pooled = (over1 + over2) / (n1 + n2)
    spread = (pooled * (1 - pooled) * (1 / n1 + 1 / n2)) ** 0.5
    if spread == 0:
        return 1.0
    z = abs(over1 / n1 - over2 / n2) / spread
    return math.erfc(z / math.sqrt(2))


def compare(db: Database, road: str, km_from: float, started_at: str, simulated: bool) -> dict:
    started = datetime.fromisoformat(started_at)
    target = segment_of(km_from)
    found = db.rows(
        """SELECT j.id, j.site_id, j.recorded_at, j.duration_s, s.km, v.sha256
           FROM jobs j JOIN sites s ON s.id = j.site_id LEFT JOIN videos v ON v.id = j.video_id
           WHERE j.status = 'done' AND s.road = ? AND s.simulated = ? ORDER BY j.id""",
        road, int(simulated),
    )
    jobs = {(j["site_id"], j["sha256"] or j["id"]): j for j in found}
    jobs = {j["id"]: j for j in jobs.values()}

    # (here or elsewhere, before or after, hour of day) -> footage and vehicles
    groups: dict[tuple, dict] = defaultdict(_empty)

    def key(j: dict, moment: datetime) -> tuple:
        where = "here" if segment_of(j["km"]) == target else "elsewhere"
        return where, "before" if moment < started else "after", slot_start(moment).hour

    for j in jobs.values():
        begin = datetime.fromisoformat(j["recorded_at"])
        end = begin + timedelta(seconds=j["duration_s"])
        cuts = sorted({begin, end, *([started] if begin < started < end else [])})
        for a, b in zip(cuts, cuts[1:]):
            start = slot_start(a)
            while start < b:
                after = start + timedelta(hours=SLOT_HOURS)
                piece = (max(a, start), min(b, after))
                if piece[0] < piece[1]:
                    groups[key(j, piece[0])]["spans"][j["km"]].append(piece)
                start = after
    if jobs:
        marks = ",".join("?" * len(jobs))
        for p in db.rows(f"SELECT job_id, at, speed_kmh, over FROM passages WHERE job_id IN ({marks})", *jobs):
            g = groups[key(jobs[p["job_id"]], datetime.fromisoformat(p["at"]))]
            g["speeds"].append(p["speed_kmh"])
            g["over"] += p["over"]

    filmed = {period: {h for w, p, h in groups if w == "here" and p == period} for period in ("before", "after")}
    hours = sorted(filmed["before"] & filmed["after"])
    result = {"hours": hours}
    totals = {}
    for where in ("here", "elsewhere"):
        for period in ("before", "after"):
            total = _empty()
            for h in hours:
                g = groups.get((where, period, h))
                if g:
                    total["over"] += g["over"]
                    total["speeds"] += g["speeds"]
                    for km, spans in g["spans"].items():
                        total["spans"][km] += spans
            totals[where, period] = total
        result[where] = {period: _summary(totals[where, period]) for period in ("before", "after")}

    here, there = result["here"], result["elsewhere"]
    result["change"] = result["elsewhere_change"] = result["effect"] = result["p_value"] = None
    if here["before"]["enough_data"] and here["after"]["enough_data"]:
        result["change"] = round(here["after"]["share_over"] - here["before"]["share_over"], 3)
        b, a = totals["here", "before"], totals["here", "after"]
        result["p_value"] = round(two_share_p(b["over"], len(b["speeds"]), a["over"], len(a["speeds"])), 4)
        if there["before"]["enough_data"] and there["after"]["enough_data"]:
            result["elsewhere_change"] = round(there["after"]["share_over"] - there["before"]["share_over"], 3)
            result["effect"] = round(result["change"] - result["elsewhere_change"], 3)
    if result["change"] is None:
        result["verdict"] = "too_early"
        return result
    # A clear result needs a change bigger than chance here, in the same direction as
    # the change compared with the rest of the road.
    beyond = result["effect"] if result["effect"] is not None else result["change"]
    clear = result["p_value"] < 0.05 and result["change"] * beyond > 0
    if clear and result["change"] < 0:
        result["verdict"] = "clear_drop"
    elif clear:
        result["verdict"] = "clear_rise"
    else:
        result["verdict"] = "no_clear_change"
    return result
