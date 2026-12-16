import subprocess
import sys

import pytest

from roadsentry.db import Database
from scripts.evaluate import compare, report


@pytest.fixture
def db(tmp_path):
    """One result with two measured cars: number 10 at 43 km/h and number 30 at 48 km/h."""
    db = Database(tmp_path / "roadsentry.db")
    s = db.insert("sites", name="a", road="r", km=1, limit_kmh=50, points="[]", width_m=7,
                  length_m=30, frame_width=1, frame_height=1)
    j = db.insert("jobs", site_id=s, recorded_at="2026-12-17T10:00:00", status="done")
    for t, speed in [(10, 43), (30, 48)]:
        db.insert("passages", job_id=j, track_id=t, label="car", at="x", video_s=t, speed_kmh=speed,
                  peak_kmh=speed, margin_kmh=2, limit_kmh=50, over=0)
    return db


def drive(track, true_kmh, condition="day"):
    return dict(job_id="1", track=track, true_kmh=true_kmh, condition=condition)


def test_errors_are_measured_minus_true(db):
    assert compare(db, [drive("10", "40", "Day "), drive("30", "50")]) == {"day": [3.0, -2.0]}


def test_table_shows_average_bias_and_worst(db):
    table = report(compare(db, [drive("10", "40"), drive("30", "52")]))  # 3 too fast, 4 too slow
    assert table.splitlines()[-1] == "| day | 2 | 2 | 3.5 km/h | -0.5 km/h | 4.0 km/h |"


def test_missed_drives_are_counted_not_hidden(db):
    table = report(compare(db, [drive("10", "40"), drive("", "40"), drive("", "40", "night")]))
    assert "| day | 2 | 1 | 3.0 km/h | +3.0 km/h | 3.0 km/h |" in table
    assert "| night | 1 | 0 | none | none | none |" in table


def test_wrong_vehicle_number_is_an_error(db):
    with pytest.raises(SystemExit, match="Result 1 has no measured vehicle 99"):
        compare(db, [drive("99", "40")])


def test_command_from_the_field_guide(db, tmp_path):
    # Excel saves CSV files with a hidden mark at the start.
    (tmp_path / "drives.csv").write_text("job_id,track,true_kmh,condition\n1,10,40,day\n", encoding="utf-8-sig")
    done = subprocess.run(
        [sys.executable, "-m", "scripts.evaluate", str(tmp_path / "drives.csv")],
        capture_output=True, text=True, env={"ROADSENTRY_DATA": str(tmp_path)},
    )
    assert "| day | 1 | 1 | 3.0 km/h | +3.0 km/h | 3.0 km/h |" in done.stdout, done.stderr
