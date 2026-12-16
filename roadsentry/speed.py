"""Speed of one tracked vehicle from its positions on the road."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

WINDOW_S = 1.0
MIN_SPAN_S = 0.6
MIN_SAMPLES = 5
MIN_MOVED_M = 3.0
MAX_PLAUSIBLE_KMH = 250.0


@dataclass
class TrackSpeed:
    speed_kmh: float  # median of the one-second windows
    peak_kmh: float  # fastest window after a median filter
    margin_kmh: float  # plus/minus, random and calibration error together
    along_m: float  # signed distance along the road; positive is away from camera
    moved_m: float  # straight distance between the first and last position
    times: np.ndarray
    window_kmh: np.ndarray


def _slope(t: np.ndarray, values: np.ndarray) -> np.ndarray:
    centred = t - t.mean()
    return centred @ (values - values.mean(axis=0)) / (centred @ centred)


def longest_smooth_part(t: np.ndarray, m: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Cut the track where the position jumps, and keep the longest part.

    A jump means the tracker moved one number from one vehicle to another. Fitting
    a line across it would turn two slow cars into one very fast one.
    """
    if len(t) < 3:
        return t, m
    dt = np.diff(t)
    typical = np.median(np.diff(m, axis=0) / dt[:, None], axis=0)
    surprise = np.linalg.norm(np.diff(m, axis=0) - typical * dt[:, None], axis=1)
    cuts = np.flatnonzero(surprise > 2.0 + 3.0 * dt) + 1
    parts = np.split(np.arange(len(t)), cuts)
    best = max(parts, key=lambda p: t[p[-1]] - t[p[0]])
    return t[best], m[best]


def fastest_measurable_kmh(length_m: float, frame_gap_s: float) -> float:
    """A vehicle faster than this crosses the rectangle before it can be timed."""
    return length_m / (MIN_SPAN_S + 2 * frame_gap_s) * 3.6


def measure(times, metres, calibration_error: float = 0.05) -> TrackSpeed | None:
    """Return the speed of a track, or None when there is too little to measure.

    Speed is a straight-line fit over each one-second window. A fit uses every
    position, so one jumpy box moves it much less than a first-to-last distance.
    """
    t = np.asarray(times, dtype=float)
    m = np.asarray(metres, dtype=float).reshape(-1, 2)
    t, m = longest_smooth_part(t, m)
    if len(t) < MIN_SAMPLES or t[-1] - t[0] < MIN_SPAN_S:
        return None

    mids, speeds, fit_errors = [], [], []
    for i in range(len(t)):
        inside = (t >= t[i]) & (t <= t[i] + WINDOW_S + 1e-6)
        tw = t[inside]
        if len(tw) < MIN_SAMPLES or tw[-1] - tw[0] < MIN_SPAN_S:
            continue
        velocity = _slope(tw, m[inside])
        speeds.append(float(np.hypot(*velocity)) * 3.6)
        mids.append(float(tw.mean()))
        left = (m[inside] - m[inside].mean(axis=0)) - np.outer(tw - tw.mean(), velocity)
        spread = np.sqrt((left**2).sum() / 2 / (len(tw) - 2))
        fit_errors.append(float(spread / np.sqrt(((tw - tw.mean()) ** 2).sum())) * 3.6)
    if not speeds:
        return None

    window = np.array(speeds)
    typical = float(np.median(window))
    if typical > MAX_PLAUSIBLE_KMH:
        return None
    smooth = np.array(
        [np.median(window[max(0, i - 2) : i + 3]) for i in range(len(window))]
    )
    # Windows overlap, so count only the independent ones.
    independent = max(1.0, (t[-1] - t[0]) / WINDOW_S)
    scatter = 1.4826 * float(np.median(np.abs(window - typical)))
    random_error = max(scatter, float(np.median(fit_errors))) / independent**0.5
    margin = float(np.hypot(2 * random_error, calibration_error * typical))
    return TrackSpeed(
        speed_kmh=typical,
        peak_kmh=float(smooth.max()),
        margin_kmh=margin,
        along_m=float(m[-1, 1] - m[0, 1]),
        moved_m=float(np.linalg.norm(m[-1] - m[0])),
        times=np.array(mids),
        window_kmh=window,
    )
