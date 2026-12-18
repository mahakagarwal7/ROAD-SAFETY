"""Turn measured tracks into violations for an officer to review."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .config import HEAVY, TWO_WHEELERS
from .speed import TrackSpeed

OVERSPEED, WRONG_WAY, NEAR_MISS = "over_speed", "wrong_way", "near_miss"

WRONG_WAY_MIN_M = 8.0
WRONG_WAY_MIN_KMH = 10.0
NEAR_MISS_GAP_M = 1.5
NEAR_MISS_MIN_KMH = 20.0
PEDESTRIAN_MAX_KMH = 12.0
HALF_WIDTH_M = {
    "car": 0.9, "motorcycle": 0.4, "bicycle": 0.3, "bus": 1.3, "truck": 1.3,
    "auto-rickshaw": 0.7, "tractor": 1.1,
}


@dataclass
class Track:
    id: int
    label: str
    times: list[float] = field(default_factory=list)
    metres: list = field(default_factory=list)
    speed: TrackSpeed | None = None


@dataclass
class Violation:
    kind: str
    track_id: int
    label: str
    time_s: float
    speed_kmh: float | None
    peak_kmh: float | None
    margin_kmh: float | None
    limit_kmh: float
    detail: str


def limit_for(label: str, limit: float, heavy_limit: float | None) -> float:
    return heavy_limit if heavy_limit and label in HEAVY else limit


def is_over(speed: TrackSpeed, limit: float) -> bool:
    """Only when even the low end of the estimate is above the limit."""
    return speed.speed_kmh - speed.margin_kmh > limit


def is_rider_or_occupant(person, vehicle, vehicle_label: str) -> bool:
    """A person box that belongs to a vehicle and is not someone on foot."""
    px1, py1, px2, py2 = person
    vx1, vy1, vx2, vy2 = vehicle
    overlap = max(0, min(px2, vx2) - max(px1, vx1)) * max(0, min(py2, vy2) - max(py1, vy1))
    share = overlap / max(1e-6, (px2 - px1) * (py2 - py1))
    if vehicle_label in TWO_WHEELERS:
        return share > 0.3
    feet_above_wheels = (vy2 - py2) > 0.15 * (vy2 - vy1)
    return share > 0.9 and feet_above_wheels


def find_violations(
    tracks: list[Track], limit: float, heavy_limit: float | None = None, direction: str = "both"
) -> list[Violation]:
    """direction is the legal travel direction in the marked area: away, towards or both."""
    found: list[Violation] = []
    vehicles = [t for t in tracks if t.label != "person" and t.speed]
    people = [
        t
        for t in tracks
        # No speed means we cannot rule out a rider, so it is not enough for an alert.
        if t.label == "person" and t.speed and t.speed.speed_kmh <= PEDESTRIAN_MAX_KMH
    ]

    for v in vehicles:
        s, v_limit = v.speed, limit_for(v.label, limit, heavy_limit)
        base = dict(
            track_id=v.id,
            label=v.label,
            speed_kmh=s.speed_kmh,
            peak_kmh=s.peak_kmh,
            margin_kmh=s.margin_kmh,
            limit_kmh=v_limit,
        )
        if is_over(s, v_limit):
            over = s.speed_kmh - v_limit
            detail = f"{over:.0f} km/h above the {v_limit:.0f} km/h limit"
            if v_limit < limit and not is_over(s, limit):
                # Only the lower heavy-vehicle limit makes this a violation. A wrong
                # vehicle name would make it a false alert, so an officer checks.
                detail += f". Within the {limit:.0f} km/h car limit: check it is a {v.label}"
            found.append(
                Violation(
                    kind=OVERSPEED,
                    time_s=float(s.times[int(s.window_kmh.argmax())]),
                    detail=detail,
                    **base,
                )
            )
        sign = {"away": 1, "towards": -1}.get(direction)
        if sign and s.along_m * sign <= -WRONG_WAY_MIN_M and s.speed_kmh >= WRONG_WAY_MIN_KMH:
            found.append(
                Violation(
                    kind=WRONG_WAY,
                    time_s=float(np.mean(v.times)),
                    detail=f"Moved {abs(s.along_m):.0f} m against the legal direction",
                    **base,
                )
            )

        closest = None
        if s.speed_kmh >= NEAR_MISS_MIN_KMH:
            for p in people:
                gaps = _gaps(v, p)
                if len(gaps) >= 2:
                    # Second-smallest gap: one bad box cannot raise an alert alone.
                    gap, when = sorted(gaps)[1]
                    if gap < NEAR_MISS_GAP_M and (closest is None or gap < closest[0]):
                        closest = (gap, when)
        if closest:
            found.append(
                Violation(
                    kind=NEAR_MISS,
                    time_s=closest[1],
                    detail=f"Passed about {closest[0]:.1f} m from a person on foot",
                    **base,
                )
            )
    return sorted(found, key=lambda v: v.time_s)


def _gaps(vehicle: Track, person: Track) -> list[tuple[float, float]]:
    where = dict(zip(person.times, person.metres))
    half = HALF_WIDTH_M.get(vehicle.label, 0.9)
    return [
        (max(0.0, float(np.hypot(*(np.subtract(m, where[t])))) - half), t)
        for t, m in zip(vehicle.times, vehicle.metres)
        if t in where
    ]
