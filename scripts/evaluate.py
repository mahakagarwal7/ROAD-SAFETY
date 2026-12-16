"""Compare measured speeds with known speeds and print the error table for the README.

Make a CSV with one row for each test drive past the camera:

    job_id,track,true_kmh,condition
    12,7,40,day
    12,31,50,day
    15,,40,night

job_id is the number in the results page address. track is the vehicle number in
the results table: 7 for "car 7". true_kmh is the GPS speed. Leave track empty
when the test vehicle was not measured, so that it counts as missed.

Run: python -m scripts.evaluate drives.csv
"""

from __future__ import annotations

import csv
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

from roadsentry import config
from roadsentry.db import Database


def compare(db: Database, drives: list[dict]) -> dict[str, list[float | None]]:
    """Signed error in km/h for each drive, grouped by condition. None means missed."""
    errors = defaultdict(list)
    for d in drives:
        error = None
        if d["track"].strip():
            found = db.one(
                "SELECT speed_kmh FROM passages WHERE job_id = ? AND track_id = ?",
                int(d["job_id"]), int(d["track"]),
            )
            if not found:
                raise SystemExit(f"Result {d['job_id']} has no measured vehicle {d['track']}.")
            error = found["speed_kmh"] - float(d["true_kmh"])
        errors[d["condition"].strip().lower()].append(error)
    return errors


def report(errors: dict[str, list[float | None]]) -> str:
    lines = [
        "| Condition | Drives | Measured | Mean absolute error | Bias | Worst error |",
        "|---|---|---|---|---|---|",
    ]
    for condition, values in errors.items():
        e = np.array([v for v in values if v is not None])
        numbers = (
            f"{np.abs(e).mean():.1f} km/h | {e.mean():+.1f} km/h | {np.abs(e).max():.1f} km/h"
            if len(e) else "none | none | none"
        )
        lines.append(f"| {condition} | {len(values)} | {len(e)} | {numbers} |")
    return "\n".join(lines)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with Path(sys.argv[1]).open(newline="", encoding="utf-8-sig") as f:
        print(report(compare(Database(config.DATA_DIR / "roadsentry.db"), list(csv.DictReader(f)))))
