import csv
import io
import re

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from roadsentry import app as web
from roadsentry import config, pipeline, sample
from roadsentry.calibration import Calibration
from roadsentry.db import Database
from roadsentry.pipeline import Detection

QUAD = [[60, 230], [260, 230], [220, 40], [100, 40]]
FPS, KMH = 15, 70
WHEN = "2026-12-10T18:30"


class RunNow:
    """Does the work at once instead of in the background."""

    def submit(self, fn, *args):
        fn(*args)

    def shutdown(self, **_):
        pass


class OneCar:
    """Stands in for YOLO: one car driving away at a steady speed."""

    def __init__(self):
        self.n = 0
        self.to_pixels = np.linalg.inv(Calibration(QUAD, 8, 50).matrix)

    def __call__(self, frame):
        y = 2 + KMH / 3.6 * self.n / FPS
        self.n += 1
        if y > 48:
            return []
        px, py = cv2.perspectiveTransform(np.array([[[4.0, y]]]), self.to_pixels)[0, 0]
        return [Detection(1, "car", 0.9, (px - 10, py - 15, px + 10, py))]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(web, "db", Database(tmp_path / "t.db"))
    monkeypatch.setattr(pipeline, "YoloDetector", OneCar)
    with TestClient(web.app) as c:
        monkeypatch.setattr(web, "worker", RunNow())
        yield c


@pytest.fixture
def video(tmp_path):
    return make_video(tmp_path / "road.mp4")


def make_video(path, fps=FPS):
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (320, 240))
    for _ in range(45):
        out.write(np.full((240, 320, 3), 90, np.uint8))
    out.release()
    return path


def upload(client, video, name="road.mp4"):
    return client.post("/api/videos", files={"file": (name, video.read_bytes())})


def place(video_id, **kw):
    return {"video_id": video_id, "name": "=Test place", "road": "NH 99", "km": 43, "limit_kmh": 50,
            "points": QUAD, "width_m": 8, "length_m": 50, "direction": "towards", **kw}


def measure_video(client, video):
    v = upload(client, video).json()["id"]
    s = client.post("/api/sites", json=place(v)).json()["id"]
    return run(client, v, s)


def run(client, video_id, site_id):
    r = client.post("/api/jobs", json={"video_id": video_id, "site_id": site_id, "recorded_at": WHEN})
    return client.get(f"/api/jobs/{r.json()['id']}").json()


# --- page ---------------------------------------------------------------------------

def scripts(client) -> dict[str, str]:
    """app.js and every module it imports, directly or later on demand."""
    found, todo = {}, ["app.js"]
    while todo:
        path = todo.pop()
        if path in found:
            continue
        got = client.get("/" + path)
        assert got.status_code == 200, path
        found[path] = got.text
        folder = path.rsplit("/", 1)[0] + "/" if "/" in path else ""
        for link in re.findall(r"""(?:from|import\()\s*["'](\.{1,2}/[\w./-]+)["']""", got.text):
            parts = (folder + link).split("/")
            out = []
            for part in parts:
                if part == "..":
                    out.pop()
                elif part not in (".", ""):
                    out.append(part)
            todo.append("/".join(out))
    return found


def test_page_and_everything_it_loads(client):
    page = client.get("/").text
    style = client.get("/style.css").text
    links = re.findall(r'(?:src|href)="([\w./]+\.\w+)"', page) + re.findall(r"url\(([\w./]+)\)", style)
    assert {"app.js", "style.css", "vendor/overpass.woff2", "vendor/gsap.min.js"} <= set(links)
    for link in links:
        assert client.get("/" + link).status_code == 200, link
    assert {"js/scene/world.js", "js/scene/riskroad.js", "vendor/three.min.js"} <= set(scripts(client))


def test_script_only_uses_parts_that_are_on_the_page(client):
    page = client.get("/").text
    code = "\n".join(scripts(client).values())
    used = set(re.findall(r'\$\("([\w-]+)"\)', code))
    assert used and used <= set(re.findall(r'id="([\w-]+)"', page))


# --- normal use -----------------------------------------------------------------

def test_from_upload_to_evidence(client, video):
    v = upload(client, video).json()
    assert client.get(f"/api/videos/{v['id']}/frame.jpg").headers["content-type"] == "image/jpeg"
    check = client.post(f"/api/videos/{v['id']}/calibration",
                        json={"points": QUAD, "width_m": 8, "length_m": 50}).json()
    assert check["image"].startswith("data:image/jpeg") and check["fastest_kmh"] == 245
    s = client.post("/api/sites", json=place(v["id"])).json()["id"]
    assert client.get("/api/sites").json()[0]["points"] == QUAD

    job = run(client, v["id"], s)
    assert job["status"] == "done", job["error"]
    assert job["passages"][0]["speed_kmh"] == pytest.approx(KMH, abs=1)
    assert sorted(x["kind"] for x in job["violations"]) == ["over_speed", "wrong_way"]
    assert job["violations"][0]["at"].startswith("2026-12-10T18:30:0")
    listed, = client.get("/api/jobs").json()
    assert (listed["violations"], listed["vehicles"]) == (2, 1)

    files = f"/api/jobs/{job['id']}/files/"
    for name in ["annotated.mp4", "violation_1.mp4", "violation_1.jpg", "evidence.pdf"]:
        assert client.get(files + name).status_code == 200, name
    raw = client.get(files + "evidence.csv").content
    assert b"\r\r\n" not in raw  # Windows would otherwise show blank rows
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    assert len(rows) == 2 and rows[0]["site"] == "'=Test place"
    assert rows[0]["video_sha256"] == v["sha256"]


def test_deleting_a_result_removes_its_files(client, video, tmp_path):
    job = measure_video(client, video)
    assert (tmp_path / "jobs" / str(job["id"])).exists()
    assert client.delete(f"/api/jobs/{job['id']}").status_code == 200
    assert client.get(f"/api/jobs/{job['id']}").status_code == 404
    assert not (tmp_path / "jobs" / str(job["id"])).exists()
    assert web.db.rows("SELECT id FROM passages") == web.db.rows("SELECT id FROM violations") == []


def test_parked_vehicles_are_not_counted(client, video, monkeypatch):
    monkeypatch.setattr(pipeline, "YoloDetector",
                        lambda: lambda frame: [Detection(1, "car", 0.9, (150, 100, 170, 120))])
    job = measure_video(client, video)
    assert job["status"] == "done" and job["passages"] == [] and job["unmeasured"] == 0


def test_vehicles_seen_too_briefly_are_reported(client, video, monkeypatch):
    seen = []

    def brief(frame):
        seen.append(1)
        n = 20 * len(seen)
        return [Detection(1, "car", 0.9, (150, 80 + n, 170, 100 + n))] if len(seen) < 4 else []

    monkeypatch.setattr(pipeline, "YoloDetector", lambda: brief)
    job = measure_video(client, video)
    assert job["passages"] == [] and job["unmeasured"] == 1


def test_data_folder_can_be_moved(client, video, tmp_path, monkeypatch):
    v = upload(client, video).json()["id"]
    moved = tmp_path / "moved"
    moved.mkdir()
    (tmp_path / "videos").rename(moved / "videos")
    monkeypatch.setattr(config, "DATA_DIR", moved)
    assert client.get(f"/api/videos/{v}/frame.jpg").status_code == 200


def test_sample_places_are_added_only_once(client, video, monkeypatch):
    monkeypatch.setattr(sample, "download", lambda target: video)
    first, second = client.post("/api/demo/sample").json(), client.post("/api/demo/sample").json()
    assert first["site_ids"] == second["site_ids"] and len(client.get("/api/sites").json()) == 2


# --- mistakes it stops ------------------------------------------------------------

def test_wrong_files_are_refused_and_not_kept(client, video, tmp_path, monkeypatch):
    assert upload(client, video, "road.exe").status_code == 422
    fake = tmp_path / "fake.mp4"
    fake.write_bytes(b"not a video")
    assert upload(client, fake).status_code == 422
    slow = upload(client, make_video(tmp_path / "slow.mp4", fps=4))
    assert slow.status_code == 422 and "frames a second" in slow.json()["detail"]
    monkeypatch.setattr(config, "MAX_UPLOAD_MB", 0)
    assert upload(client, video).status_code == 413
    assert not list((tmp_path / "videos").iterdir())


def test_bad_places_are_refused(client, video):
    v = upload(client, video).json()["id"]
    assert client.post("/api/sites", json=place(v, points=QUAD[::-1])).status_code == 422
    assert client.post("/api/sites", json=place(v, limit_kmh=0)).status_code == 422
    assert client.post("/api/sites", json=place("missing")).status_code == 404


def test_too_short_a_road_says_how_much_is_needed(client, video):
    v = upload(client, video).json()["id"]
    r = client.post("/api/sites", json=place(v, length_m=15, limit_kmh=80))
    assert r.status_code == 422
    advised = int(r.json()["detail"].split("at least ")[1].split()[0])
    assert client.post("/api/sites", json=place(v, length_m=advised, limit_kmh=80)).status_code == 200


def test_place_marked_on_another_video_size_is_refused(client, video):
    v = upload(client, video).json()["id"]
    s = client.post("/api/sites", json=place(v)).json()["id"]
    with web.db.connect() as c:
        c.execute("UPDATE sites SET frame_width = 1920")
    r = client.post("/api/jobs", json={"video_id": v, "site_id": s, "recorded_at": WHEN})
    assert r.status_code == 422 and "Calibrate it again" in r.json()["detail"]


def test_files_outside_the_result_folder_cannot_be_read(client, video):
    job = measure_video(client, video)
    assert client.get(f"/api/jobs/{job['id']}/files/..%2F..%2Ft.db").status_code == 404
    with pytest.raises(web.HTTPException):
        web.job_file(job["id"], "../../t.db")


# --- failures ---------------------------------------------------------------------

def test_failed_job_says_why(client, video, monkeypatch):
    monkeypatch.setattr(pipeline, "process", lambda *a, **k: 1 / 0)
    job = measure_video(client, video)
    assert job["status"] == "failed" and "division" in job["error"]


def test_stopping_the_server_ends_the_job(client, video):
    web.stopping.set()
    job = measure_video(client, video)
    assert job["status"] == "failed" and "server stopped" in job["error"]


def unfinished_job():
    s = web.db.insert("sites", name="a", road="NH 1", km=43, limit_kmh=80, points="[]", width_m=7,
                      length_m=30, frame_width=1, frame_height=1)
    return web.db.insert("jobs", site_id=s, recorded_at=WHEN, status="running")


def test_job_left_by_a_crash_is_marked_failed(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "db", Database(tmp_path / "t.db"))
    j = unfinished_job()
    with TestClient(web.app) as c:
        job = c.get(f"/api/jobs/{j}").json()
    assert job["status"] == "failed" and "Run it again" in job["error"]


def test_second_server_does_not_touch_running_jobs(client):
    j = unfinished_job()
    with pytest.raises(RuntimeError, match="already"):
        with TestClient(web.app):
            pass
    assert client.get(f"/api/jobs/{j}").json()["status"] == "running"
    assert client.delete(f"/api/jobs/{j}").status_code == 409
