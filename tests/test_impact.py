import pytest
from fastapi.testclient import TestClient

from roadsentry import app as web
from roadsentry import config, intelligence, simulate
from roadsentry.db import Database

VAN = "2026-12-14T00:00:00"


@pytest.fixture
def db(tmp_path):
    return Database(tmp_path / "d.db")


@pytest.fixture
def client(tmp_path, db, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(web, "db", db)
    with TestClient(web.app) as c:
        yield c


def place(db, km=32, road="NH 16"):
    return db.insert("sites", name=f"km {km}", road=road, km=km, limit_kmh=80, points="[]",
                     width_m=7, length_m=30, frame_width=1, frame_height=1)


def film(db, site, start, over, under, seconds=3600):
    """One hour of video with `over` vehicles above the limit and `under` below it."""
    video = f"v{site}-{start}"
    db.insert("videos", id=video, filename="f", path="p", sha256=video)
    job = db.insert("jobs", site_id=site, video_id=video, recorded_at=start, status="done",
                    duration_s=seconds)
    for speed in [95] * over + [70] * under:
        db.insert("passages", job_id=job, label="car", at=start, speed_kmh=speed,
                  peak_kmh=speed, margin_kmh=0, limit_kmh=80, over=int(speed > 80))


def test_clear_drop_after_the_van(db):
    s = place(db)
    film(db, s, "2026-12-10T18:00:00", over=40, under=60)
    film(db, s, "2026-12-16T18:00:00", over=10, under=90)
    r = intelligence.compare(db, "NH 16", 30, VAN, False)
    assert r["verdict"] == "clear_drop"
    assert r["here"]["before"]["share_over"] == 0.4 and r["here"]["after"]["share_over"] == 0.1
    assert r["change"] == -0.3 and r["hours"] == [18]


def test_a_few_vehicles_are_too_early_to_tell(db):
    s = place(db)
    film(db, s, "2026-12-10T18:00:00", over=40, under=60)
    film(db, s, "2026-12-16T18:00:00", over=1, under=9)
    assert intelligence.compare(db, "NH 16", 30, VAN, False)["verdict"] == "too_early"


def test_only_the_same_hours_of_day_are_compared(db):
    s = place(db)
    film(db, s, "2026-12-10T18:00:00", over=40, under=60)  # evening before
    film(db, s, "2026-12-16T08:00:00", over=5, under=95)  # morning after
    r = intelligence.compare(db, "NH 16", 30, VAN, False)
    assert r["hours"] == [] and r["verdict"] == "too_early"


def test_a_drop_everywhere_on_the_road_is_not_the_van(db):
    here, there = place(db, km=32), place(db, km=12)
    for s in (here, there):
        film(db, s, "2026-12-10T18:00:00", over=40, under=60)
        film(db, s, "2026-12-16T18:00:00", over=10, under=90)
    r = intelligence.compare(db, "NH 16", 30, VAN, False)
    assert r["change"] == -0.3 and r["elsewhere_change"] == -0.3 and r["effect"] == 0
    assert r["verdict"] == "no_clear_change"


def test_small_difference_is_not_clear(db):
    s = place(db)
    film(db, s, "2026-12-10T18:00:00", over=20, under=80)
    film(db, s, "2026-12-16T18:00:00", over=17, under=83)
    assert intelligence.compare(db, "NH 16", 30, VAN, False)["verdict"] == "no_clear_change"


def test_recording_that_spans_the_start_is_split(db):
    s = place(db)
    film(db, s, "2026-12-13T23:00:00", over=0, under=0, seconds=7200)
    r = intelligence.compare(db, "NH 16", 30, VAN, False)
    assert r["here"]["before"]["observed_hours"] == r["here"]["after"]["observed_hours"] == 0


def test_two_share_p():
    assert intelligence.two_share_p(40, 100, 10, 100) < 0.001
    assert intelligence.two_share_p(20, 100, 20, 100) == 1.0
    assert intelligence.two_share_p(0, 0, 1, 10) == 1.0


# --- through the server ---------------------------------------------------------------

def test_log_a_van_and_see_the_result(client, db):
    s = place(db)
    film(db, s, "2026-12-10T18:00:00", over=40, under=60)
    film(db, s, "2026-12-16T18:00:00", over=10, under=90)
    got = client.post("/api/actions", json={"road": "NH 16", "km": 33.5, "started_at": VAN, "note": "Van 2"})
    assert got.status_code == 200
    [action] = client.get("/api/actions").json()
    assert action["km_from"] == 30 and action["km_to"] == 35 and action["note"] == "Van 2"
    assert action["result"]["verdict"] == "clear_drop"
    assert client.delete(f"/api/actions/{action['id']}").status_code == 200
    assert client.get("/api/actions").json() == []


def test_van_on_an_unmeasured_road_is_refused(client):
    got = client.post("/api/actions", json={"road": "NH 99", "km": 3, "started_at": VAN})
    assert got.status_code == 422 and "measured" in got.json()["detail"]
    assert client.post("/api/actions", json={"road": "", "km": 3, "started_at": VAN}).status_code == 422


def test_simulated_district_shows_a_van_that_worked(client):
    client.post("/api/demo/district")
    [action] = client.get("/api/actions").json()
    assert action["simulated"] and action["road"] == simulate.ROAD
    assert action["result"]["verdict"] == "clear_drop"
    assert client.get("/api/actions?simulated=false").json() == []
    client.delete("/api/demo/district")
    assert client.get("/api/actions").json() == []
