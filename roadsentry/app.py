"""Web API and pages. Runs on this computer only, unless you change the host."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import math
import shutil
import sqlite3
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

import cv2
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import config, evidence, intelligence, pipeline, sample, simulate
from .calibration import Calibration, CalibrationError
from .db import Database, insert
from .rules import is_over, limit_for
from .speed import MIN_MOVED_M, fastest_measurable_kmh

log = logging.getLogger("roadsentry")
STATIC = Path(__file__).parent / "static"
SUFFIXES = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}

db = Database(config.DATA_DIR / "roadsentry.db")
worker = ThreadPoolExecutor(max_workers=1)
stopping = threading.Event()


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Held until this process ends, even after a crash. It stops a second server
    # from marking the first one's running jobs as failed.
    lock = sqlite3.connect(db.path.with_name("server.lock"), timeout=0, check_same_thread=False)
    try:
        lock.execute("BEGIN EXCLUSIVE")
    except sqlite3.OperationalError as error:
        lock.close()
        raise RuntimeError(f"RoadSentry is already running with the data folder {db.path.parent}.") from error
    stopping.clear()
    with db.connect() as c:
        c.execute(
            "UPDATE jobs SET status = 'failed', error = 'The server stopped during this job. "
            "Run it again.' WHERE status IN ('queued', 'running')"
        )
    yield
    stopping.set()  # ends the running job at its next picture, so Ctrl+C does not hang
    worker.shutdown(wait=False, cancel_futures=True)
    lock.close()


app = FastAPI(title="RoadSentry AI", lifespan=lifespan)


class CalibrationIn(BaseModel):
    points: list[list[float]]
    width_m: float = Field(gt=0, le=100)
    length_m: float = Field(gt=0, le=500)

    def build(self) -> Calibration:
        try:
            return Calibration(self.points, self.width_m, self.length_m)
        except CalibrationError as error:
            raise HTTPException(422, str(error)) from error


class SiteIn(CalibrationIn):
    video_id: str
    name: str = Field(min_length=1, max_length=120)
    road: str = Field(min_length=1, max_length=120)
    km: float = Field(ge=0, le=10000)
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    limit_kmh: float = Field(ge=5, le=200)
    heavy_limit_kmh: float | None = Field(None, ge=5, le=200)
    direction: Literal["away", "towards", "both"] = "both"
    calibration_error: float = Field(0.05, ge=0.01, le=0.5)


class JobIn(BaseModel):
    video_id: str
    site_id: int
    recorded_at: datetime

    @field_validator("recorded_at")
    @classmethod
    def local_time(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=None, microsecond=0)


def need(table: str, key) -> dict:
    row = db.one(f"SELECT * FROM {table} WHERE id = ?", key)
    if not row:
        raise HTTPException(404, f"No such {table[:-1]}.")
    return row


def job_dir(job_id: int) -> Path:
    return config.DATA_DIR / "jobs" / str(job_id)


def video_path(video: dict) -> Path:
    """Only the file name is stored, so the data folder can be moved."""
    return config.DATA_DIR / "videos" / video["path"]


def frame_gap(fps: float) -> float:
    return max(1, round(fps / config.TARGET_FPS)) / fps


def register_video(path: Path, filename: str) -> dict:
    info = pipeline.video_info(path)
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    row = dict(
        id=path.stem, filename=filename, path=path.name, sha256=digest,
        width=info["width"], height=info["height"], duration_s=info["duration_s"], fps=info["fps"],
    )
    db.insert("videos", **row)
    return row


@app.post("/api/videos")
def upload_video(file: UploadFile):
    name = Path(file.filename or "video").name
    suffix = Path(name).suffix.lower()
    if suffix not in SUFFIXES:
        raise HTTPException(422, f"Use one of these video types: {', '.join(sorted(SUFFIXES))}.")
    folder = config.DATA_DIR / "videos"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}{suffix}"
    size = 0
    try:
        with path.open("wb") as out:
            while chunk := file.file.read(1 << 20):
                size += len(chunk)
                if size > config.MAX_UPLOAD_MB << 20:
                    raise HTTPException(413, f"The video is larger than {config.MAX_UPLOAD_MB} MB.")
                out.write(chunk)
        return register_video(path, name)
    except pipeline.VideoError as error:
        path.unlink(missing_ok=True)
        raise HTTPException(422, str(error)) from error
    except HTTPException:
        path.unlink(missing_ok=True)
        raise


def first_frame(video: dict):
    for _, frame in pipeline.read_frames(video_path(video), 1, video["fps"]):
        return frame
    raise HTTPException(422, "This video has no readable pictures.")


@app.get("/api/videos/{video_id}/frame.jpg")
def frame(video_id: str):
    _, data = cv2.imencode(".jpg", first_frame(need("videos", video_id)), [cv2.IMWRITE_JPEG_QUALITY, 88])
    return Response(data.tobytes(), media_type="image/jpeg")


@app.post("/api/videos/{video_id}/calibration")
def check_calibration(video_id: str, body: CalibrationIn):
    calibration, video = body.build(), need("videos", video_id)
    picture = calibration.top_down(first_frame(video))
    _, data = cv2.imencode(".jpg", picture)
    far = [(a + b) / 2 for a, b in zip(body.points[2], body.points[3])]
    return {
        "image": "data:image/jpeg;base64," + base64.b64encode(data.tobytes()).decode(),
        "far_metres_per_pixel": round(calibration.metres_per_pixel(far), 3),
        "fastest_kmh": round(fastest_measurable_kmh(body.length_m, frame_gap(video["fps"]))),
    }


@app.get("/api/sites")
def list_sites():
    rows = db.rows("SELECT * FROM sites WHERE simulated = 0 ORDER BY id DESC")
    return [{**r, "points": json.loads(r["points"])} for r in rows]


@app.post("/api/sites")
def create_site(body: SiteIn):
    body.build()
    video = need("videos", body.video_id)
    gap = frame_gap(video["fps"])
    fastest = fastest_measurable_kmh(body.length_m, gap)
    if fastest < 1.5 * body.limit_kmh:
        metres = math.ceil(body.length_m * 1.5 * body.limit_kmh / fastest)
        raise HTTPException(
            422,
            f"In {body.length_m:g} m, vehicles above {fastest:.0f} km/h pass too quickly to be timed. "
            f"Mark a longer part of the road, at least {metres} m for this limit.",
        )
    values = body.model_dump(exclude={"video_id"})
    values["points"] = json.dumps(values["points"])
    site_id = db.insert(
        "sites", **values, frame_width=video["width"], frame_height=video["height"]
    )
    return {"id": site_id}


@app.post("/api/jobs")
def create_job(body: JobIn):
    video, site = need("videos", body.video_id), need("sites", body.site_id)
    if (video["width"], video["height"]) != (site["frame_width"], site["frame_height"]):
        raise HTTPException(
            422,
            f"This place was calibrated on {site['frame_width']}x{site['frame_height']} video, "
            f"but this file is {video['width']}x{video['height']}. Calibrate it again.",
        )
    job_id = db.insert(
        "jobs", site_id=site["id"], video_id=video["id"], recorded_at=body.recorded_at.isoformat()
    )
    worker.submit(run_job, job_id)
    return {"id": job_id}


def run_job(job_id: int) -> None:
    def update(**values) -> None:
        sets = ", ".join(f"{k} = ?" for k in values)
        with db.connect() as c:
            c.execute(f"UPDATE jobs SET {sets} WHERE id = ?", (*values.values(), job_id))

    last = 0.0

    def progress(value: float) -> None:
        nonlocal last
        if stopping.is_set():
            raise RuntimeError("The server stopped during this job. Run it again.")
        if value - last >= 0.01 or value >= 1:
            last = value
            update(progress=value)

    try:
        job = need("jobs", job_id)
        site, video = need("sites", job["site_id"]), need("videos", job["video_id"])
        update(status="running")
        folder = job_dir(job_id)
        result = pipeline.process(
            video_path(video), folder,
            Calibration(json.loads(site["points"]), site["width_m"], site["length_m"]),
            limit=site["limit_kmh"], heavy_limit=site["heavy_limit_kmh"],
            direction=site["direction"], calibration_error=site["calibration_error"],
            progress=progress,
        )
        start = datetime.fromisoformat(job["recorded_at"])

        def clock(seconds: float) -> str:
            return (start + timedelta(seconds=seconds)).isoformat(timespec="seconds")

        violations, unmeasured = [], 0
        with db.connect() as c:
            for t in result.tracks:
                if t.label == "person":
                    continue
                if not t.speed:
                    moved = max(abs(m[1] - t.metres[0][1]) for m in t.metres)
                    unmeasured += moved >= MIN_MOVED_M
                    continue
                if t.speed.moved_m < MIN_MOVED_M:
                    continue  # parked or standing in a jam
                limit = limit_for(t.label, site["limit_kmh"], site["heavy_limit_kmh"])
                insert(
                    c, "passages", job_id=job_id, track_id=t.id, label=t.label,
                    at=clock(t.times[0]), video_s=sum(t.times) / len(t.times),
                    speed_kmh=t.speed.speed_kmh, peak_kmh=t.speed.peak_kmh,
                    margin_kmh=t.speed.margin_kmh, limit_kmh=limit, over=int(is_over(t.speed, limit)),
                )
            for n, v in enumerate(result.violations, 1):
                row = asdict(v)
                row.update(number=n, at=clock(v.time_s), video_s=row.pop("time_s"))
                insert(c, "violations", job_id=job_id, **row)
                violations.append(row)
        # Bytes, because text mode on Windows would double the line endings.
        (folder / "evidence.csv").write_bytes(
            evidence.to_csv(site, video, violations).encode("utf-8-sig")
        )
        evidence.to_pdf(
            folder / "evidence.pdf", site, video, {**job, "unmeasured": unmeasured}, violations, folder
        )
        update(status="done", progress=1.0, duration_s=result.duration_s,
               unmeasured=int(unmeasured))
    except Exception as error:
        log.exception("Job %s failed", job_id)
        try:
            update(status="failed", error=str(error)[:300] or type(error).__name__)
        except sqlite3.Error:
            log.exception("Could not record the failure of job %s", job_id)


@app.get("/api/jobs")
def list_jobs():
    return db.rows(
        """SELECT j.id, j.status, j.progress, j.error, j.recorded_at, s.name, s.road, s.km,
                  (SELECT COUNT(*) FROM violations v WHERE v.job_id = j.id) AS violations,
                  (SELECT COUNT(*) FROM passages p WHERE p.job_id = j.id) AS vehicles
           FROM jobs j JOIN sites s ON s.id = j.site_id
           WHERE s.simulated = 0 ORDER BY j.id DESC LIMIT 50"""
    )


@app.get("/api/jobs/{job_id}")
def get_job(job_id: int):
    job = need("jobs", job_id)
    site = need("sites", job["site_id"])
    site["points"] = json.loads(site["points"])
    passages = db.rows("SELECT * FROM passages WHERE job_id = ? ORDER BY at, id", job_id)
    speeds = sorted(p["speed_kmh"] for p in passages)
    return {
        **job,
        "site": site,
        "passages": passages,
        "violations": db.rows("SELECT * FROM violations WHERE job_id = ? ORDER BY number", job_id),
        "median_kmh": speeds[len(speeds) // 2] if speeds else None,
    }


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: int):
    job = need("jobs", job_id)
    if job["status"] in ("queued", "running"):
        raise HTTPException(409, "This video is still being measured. Delete the result when it ends.")
    with db.connect() as c:
        c.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
    shutil.rmtree(job_dir(job_id), ignore_errors=True)
    return {"ok": True}


@app.get("/api/jobs/{job_id}/files/{name}")
def job_file(job_id: int, name: str):
    folder = job_dir(job_id).resolve()
    path = (folder / name).resolve()
    if path.parent != folder or not path.is_file():
        raise HTTPException(404, "No such file.")
    download = name if path.suffix in {".csv", ".pdf"} else None
    return FileResponse(path, filename=download)


@app.get("/api/district")
def district(simulated: bool = True):
    rows = intelligence.slots(db, simulated)
    return {
        "slots": rows,
        "deployments": intelligence.deployments([r for r in rows if not r["simulated"]]),
        "simulated_deployments": intelligence.deployments([r for r in rows if r["simulated"]]),
        "minimum_vehicles": intelligence.MIN_VEHICLES,
        "has_simulated": any(r["simulated"] for r in rows),
    }


class ActionIn(BaseModel):
    road: str = Field(min_length=1, max_length=120)
    km: float = Field(ge=0, le=10000)
    started_at: datetime
    note: str = Field("", max_length=200)

    @field_validator("started_at")
    @classmethod
    def local_time(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=None, microsecond=0)


@app.get("/api/actions")
def list_actions(simulated: bool = True):
    rows = db.rows(
        "SELECT * FROM actions WHERE (? OR simulated = 0) ORDER BY simulated, started_at DESC, id DESC",
        int(simulated),
    )
    return [
        {
            **a,
            "km_to": a["km_from"] + intelligence.SEGMENT_KM,
            "result": intelligence.compare(db, a["road"], a["km_from"], a["started_at"], bool(a["simulated"])),
        }
        for a in rows
    ]


@app.post("/api/actions")
def create_action(body: ActionIn):
    if not db.one("SELECT id FROM sites WHERE road = ? AND simulated = 0", body.road):
        raise HTTPException(422, "No place on this road has been measured yet.")
    action_id = db.insert(
        "actions", road=body.road, km_from=intelligence.segment_of(body.km),
        started_at=body.started_at.isoformat(), note=body.note.strip(),
    )
    return {"id": action_id}


@app.delete("/api/actions/{action_id}")
def delete_action(action_id: int):
    need("actions", action_id)
    with db.connect() as c:
        c.execute("DELETE FROM actions WHERE id = ?", (action_id,))
    return {"ok": True}


@app.post("/api/demo/district")
def load_demo_district():
    simulate.load(db)
    return {"ok": True}


@app.delete("/api/demo/district")
def clear_demo_district():
    simulate.clear(db)
    return {"ok": True}


@app.post("/api/demo/sample")
def load_sample():
    try:
        path = sample.download(config.DATA_DIR / "videos" / sample.FILENAME)
    except (OSError, RuntimeError) as error:
        raise HTTPException(502, f"The sample clip could not be downloaded: {error}") from error
    video = db.one("SELECT * FROM videos WHERE id = ?", path.stem) or register_video(
        path, sample.FILENAME
    )
    ids = []
    for s in sample.SITES:
        found = db.one("SELECT id FROM sites WHERE name = ?", s["name"])
        ids.append(
            found["id"] if found else db.insert(
                "sites", **{**s, "points": json.dumps(s["points"])},
                frame_width=video["width"], frame_height=video["height"],
            )
        )
    return {"video": video, "site_ids": ids}


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")


def main() -> None:
    import argparse

    import uvicorn

    parser = argparse.ArgumentParser(description="Run RoadSentry AI")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
