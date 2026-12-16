import pytest
from fastapi.testclient import TestClient

from roadsentry import app as web
from roadsentry import config, intelligence, simulate
from roadsentry.db import Database


@pytest.fixture
def db(tmp_path):
    return Database(tmp_path / "d.db")


@pytest.fixture
def client(tmp_path, db, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(web, "db", db)
    with TestClient(web.app) as c:
        yield c


def place(db, km=43, **kw):
    return db.insert("sites", **{**dict(name="a", road="NH 1", km=km, limit_kmh=80, points="[]",
                     width_m=7, length_m=30, frame_width=1, frame_height=1), **kw})


def recording(db, s, speeds, video="v1", start="2026-12-10T18:00:00", seconds=3600, at=None, status="done"):
    """A measured video. `speeds` has one entry for each vehicle."""
    if not db.one("SELECT id FROM videos WHERE id = ?", video):
        db.insert("videos", id=video, filename="f", path="p", sha256=video)
    j = db.insert("jobs", site_id=s, video_id=video, recorded_at=start, status=status, duration_s=seconds)
    for speed in speeds:
        db.insert("passages", job_id=j, label="car", at=at or start, speed_kmh=speed,
                  peak_kmh=speed, margin_kmh=0, limit_kmh=80, over=int(speed > 80))


# --- the numbers ----------------------------------------------------------------

def test_risk_grows_much_faster_than_speed():
    assert intelligence.risk_weight(70, 80) == intelligence.risk_weight(80, 80) == 0
    assert intelligence.risk_weight(120, 80) == pytest.approx(1.5**4 - 1)
    assert intelligence.risk_weight(120, 80) > 6 * intelligence.risk_weight(90, 80)


def test_numbers_for_one_slot(db):
    recording(db, place(db), range(51, 151), start="2026-12-10T19:10:00", seconds=1800)
    row, = intelligence.slots(db)
    assert (row["km_from"], row["km_to"], row["day"], row["hour_from"], row["hour_to"]) == (
        40, 45, "Thursday", 18, 20)
    assert row["p85_kmh"] == pytest.approx(135.2, abs=0.1)
    assert row["share_over"] == 0.7 and row["over_per_hour"] == 140  # 70 in half an hour
    expected = sum((v / 80) ** 4 - 1 for v in range(81, 151)) / 0.5
    assert row["risk_per_hour"] == pytest.approx(expected, abs=0.01)


def test_too_few_vehicles_are_not_ranked(db):
    recording(db, place(db), [120] * 29)
    row, = intelligence.slots(db)
    assert row["enough_data"] is False and row["risk_per_hour"] is None
    assert intelligence.deployments([row]) == []
    recording(db, place(db), [120], video="v2", start="2026-12-10T19:00:00", seconds=60)
    assert intelligence.slots(db)[0]["enough_data"] is True


# --- counting only once ---------------------------------------------------------

def test_same_video_measured_again_counts_once(db):
    s = place(db)
    for _ in range(5):
        recording(db, s, [100] * 7)
    row, = intelligence.slots(db)
    assert (row["vehicles"], row["enough_data"], row["observed_hours"]) == (7, False, 1)


def test_two_directions_in_one_video_are_one_hour(db):
    recording(db, place(db), [100] * 30)
    recording(db, place(db), [100] * 30)
    row, = intelligence.slots(db)
    assert (row["vehicles"], row["observed_hours"], row["over_per_hour"]) == (60, 1, 60)


def test_overlapping_recordings_do_not_add_time(db):
    s = place(db)
    recording(db, s, [100] * 30)
    recording(db, s, [100] * 30, video="v2", start="2026-12-10T18:30:00")
    row, = intelligence.slots(db)
    assert (row["vehicles"], row["observed_hours"]) == (60, 1.5)


def test_two_places_in_one_stretch_are_averaged(db):
    recording(db, place(db, km=41), [100] * 30)
    recording(db, place(db, km=44), [100] * 30, video="v2")
    row, = intelligence.slots(db)
    assert (row["observed_hours"], row["over_per_hour"]) == (2, 30)


def test_long_recording_is_split_between_slots(db):
    recording(db, place(db), [100] * 40, start="2026-12-10T17:30:00", seconds=7200, at="2026-12-10T19:00:05")
    rows = {r["hour_from"]: (r["vehicles"], r["observed_hours"]) for r in intelligence.slots(db)}
    assert rows == {16: (0, 0.5), 18: (40, 1.5)}


def test_recording_over_midnight_changes_day(db):
    recording(db, place(db), [100], start="2026-12-10T23:00:00", at="2026-12-11T00:30:00", seconds=7200)
    assert [(r["day"], r["hour_from"], r["vehicles"]) for r in intelligence.slots(db)] == [
        ("Thursday", 22, 0), ("Friday", 0, 1)]


def test_unfinished_videos_are_left_out(db):
    recording(db, place(db), [100] * 40, status="failed")
    assert intelligence.slots(db) == []


# --- where to go ------------------------------------------------------------------

def test_each_stretch_is_listed_once_worst_first(db):
    for n, (km, hour, speed) in enumerate([(12, 8, 100), (12, 18, 120), (43, 8, 140), (77, 8, 60)]):
        recording(db, place(db, km=km), [speed] * 30, video=f"v{n}", start=f"2026-12-10T{hour:02}:00:00")
    chosen = intelligence.deployments(intelligence.slots(db))
    assert [(r["km_from"], r["hour_from"]) for r in chosen] == [(40, 8), (10, 18)]


def test_only_the_top_five_are_given(db):
    for km in range(0, 40, 5):
        recording(db, place(db, km=km), [90 + km] * 30, video=f"v{km}")
    chosen = intelligence.deployments(intelligence.slots(db))
    assert [r["km_from"] for r in chosen] == [35, 30, 25, 20, 15]


# --- simulated data -----------------------------------------------------------------

def test_simulated_data_is_labelled_and_removable(client, db):
    client.post("/api/demo/district")
    client.post("/api/demo/district")  # twice does not double it
    d = client.get("/api/district").json()
    assert d["has_simulated"] and all(r["simulated"] for r in d["slots"])
    assert len(db.rows("SELECT id FROM sites")) == len(simulate.PLACES)
    assert d["deployments"] == [] and len(d["simulated_deployments"]) == 5
    assert client.get("/api/sites").json() == client.get("/api/jobs").json() == []
    assert client.get("/api/district?simulated=false").json()["slots"] == []
    client.delete("/api/demo/district")
    assert client.get("/api/district").json()["slots"] == []
    assert db.rows("SELECT id FROM passages") == []


def test_simulated_data_never_mixes_with_measured(client, db):
    recording(db, place(db, road=simulate.ROAD, km=32), [86] * 40, start="2026-12-07T18:20:00")
    measured = client.get("/api/district").json()["deployments"]
    client.post("/api/demo/district")
    assert client.get("/api/district").json()["deployments"] == measured
    client.delete("/api/demo/district")
    assert client.get("/api/district").json()["deployments"] == measured != []
