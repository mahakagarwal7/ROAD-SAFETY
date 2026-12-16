"""Video in; measured vehicles, violations and an annotated video out."""

from __future__ import annotations

import subprocess
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator

import cv2
import imageio_ffmpeg
import numpy as np

from . import config
from .calibration import Calibration
from .rules import (
    OVERSPEED, Track, Violation, find_violations, is_over, is_rider_or_occupant, limit_for,
)
from .speed import measure

WHITE, RED, YELLOW, DARK = (255, 255, 255), (46, 16, 200), (0, 184, 245), (48, 46, 43)

OUTPUT_WIDTH = 1280
MIN_FPS = 5


class VideoError(ValueError):
    """The file is not a video we can read."""


@dataclass
class Detection:
    track_id: int
    label: str
    confidence: float
    box: tuple[float, float, float, float]


@dataclass
class Result:
    tracks: list[Track]
    violations: list[Violation]
    duration_s: float
    frames_used: int
    annotated: Path
    clips: dict[int, Path] = field(default_factory=dict)
    stills: dict[int, Path] = field(default_factory=dict)


def video_info(path: Path) -> dict:
    cap = cv2.VideoCapture(str(path))
    try:
        ok, frame = cap.read()
        if not ok:
            raise VideoError("This file cannot be read as a video.")
        fps = cap.get(cv2.CAP_PROP_FPS)
        fps = fps if 1 <= fps <= 240 else 30.0
        if fps < MIN_FPS:
            raise VideoError(
                f"This video has {fps:.1f} frames a second. At least {MIN_FPS} are needed to time a vehicle."
            )
        # Some recorders do not store the length. OpenCV then gives a negative number.
        frames = max(0, int(cap.get(cv2.CAP_PROP_FRAME_COUNT)))
        return {
            "fps": fps,
            "frames": frames,
            "duration_s": frames / fps if frames else None,
            "width": frame.shape[1],
            "height": frame.shape[0],
        }
    finally:
        cap.release()


def read_frames(path: Path, stride: int, fps: float) -> Iterator[tuple[float, np.ndarray]]:
    """Yield (seconds, frame). Uses the file's own timestamps: phones vary the frame rate."""
    cap = cv2.VideoCapture(str(path))
    index, last = 0, -1.0
    try:
        while cap.grab():
            if index % stride == 0:
                ok, frame = cap.retrieve()
                if not ok:
                    break
                t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
                if t <= last:
                    t = max(index / fps, last + 1 / fps)
                last = t
                yield t, frame
            index += 1
    finally:
        cap.release()


def label_of(name: str) -> str:
    """The name we show for a model class, e.g. "tuk tuk" becomes "auto-rickshaw"."""
    return config.LABELS.get(name, name)


class YoloDetector:
    """YOLO-World (or YOLO11n) with ByteTrack. One instance per video, so track numbers never mix."""

    def __init__(self) -> None:
        from ultralytics import YOLO

        self.model = YOLO(config.MODEL)
        wanted = set(config.VEHICLES) | {"person"}
        self.names = {i: label_of(n) for i, n in self.model.names.items()}
        self.classes = [i for i, n in self.names.items() if n in wanted]

    def __call__(self, frame: np.ndarray) -> list[Detection]:
        boxes = self.model.track(
            frame,
            persist=True,
            tracker="bytetrack.yaml",
            classes=self.classes,
            conf=config.MIN_CONFIDENCE,
            agnostic_nms=True,  # one box for a vehicle that looks like both a car and a truck
            imgsz=config.IMAGE_SIZE,
            verbose=False,
        )[0].boxes
        if boxes.id is None:
            return []
        return [
            Detection(int(i), self.names[int(c)], float(p), tuple(map(float, b)))
            for i, c, p, b in zip(boxes.id, boxes.cls, boxes.conf, boxes.xyxy)
        ]


def wheels_hidden(box, others) -> bool:
    """True when a nearer vehicle covers the bottom of this one.

    The box then ends at the other vehicle, not at the road, and the speed is wrong.
    """
    x1, _, x2, y2 = box
    return any(
        oy1 < y2 < oy2 and min(x2, ox2) - max(x1, ox1) > 0.2 * (x2 - x1)
        for ox1, oy1, ox2, oy2 in others
    )


def build_tracks(
    frames: list[tuple[float, list[Detection]]],
    calibration: Calibration,
    frame_size: tuple[int, int],
    calibration_error: float,
) -> list[Track]:
    width, height = frame_size
    votes: dict[int, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    samples: dict[int, list] = defaultdict(list)
    for t, detections in frames:
        vehicles = [d for d in detections if d.label != "person"]
        for d in detections:
            if d.label == "person" and any(
                is_rider_or_occupant(d.box, v.box, v.label) for v in vehicles
            ):
                continue
            x1, _, x2, y2 = d.box
            # A box cut by the picture edge has no true ground point.
            if x1 <= 2 or x2 >= width - 2 or y2 >= height - 2:
                continue
            if d.label != "person" and wheels_hidden(
                d.box, [v.box for v in vehicles if v is not d]
            ):
                continue
            ground = calibration.to_metres([((x1 + x2) / 2, y2)])[0]
            if not calibration.contains(ground)[0]:
                continue
            votes[d.track_id][d.label] += d.confidence
            samples[d.track_id].append((t, ground))

    tracks = []
    for track_id, seen in samples.items():
        times = [t for t, _ in seen]
        metres = [m for _, m in seen]
        label = max(votes[track_id], key=votes[track_id].get)
        tracks.append(
            Track(track_id, label, times, metres, measure(times, metres, calibration_error))
        )
    return tracks


def process(
    video: Path,
    out_dir: Path,
    calibration: Calibration,
    limit: float,
    heavy_limit: float | None = None,
    direction: str = "both",
    calibration_error: float = 0.05,
    progress: Callable[[float], None] = lambda _: None,
    detector: Callable[[np.ndarray], list[Detection]] | None = None,
) -> Result:
    info = video_info(video)
    stride = max(1, round(info["fps"] / config.TARGET_FPS))
    expected = info["frames"] // stride
    detector = detector or YoloDetector()
    out_dir.mkdir(parents=True, exist_ok=True)

    frames: list[tuple[float, list[Detection]]] = []
    for n, (t, frame) in enumerate(read_frames(video, stride, info["fps"])):
        frames.append((t, detector(frame)))
        # Without a known length, move towards the end but never reach it.
        done = (n + 1) / expected if expected else n / (n + 300)
        progress(0.85 * min(1.0, done))
    if not frames:
        raise VideoError("No pictures in this video could be read.")
    reached = frames[-1][0]
    if info["duration_s"] and reached < min(0.9 * info["duration_s"], info["duration_s"] - 2):
        raise VideoError(
            f"Only the first {reached:.0f} of {info['duration_s']:.0f} seconds could be read. "
            "The file is damaged or incomplete. Copy it again from the camera."
        )

    tracks = build_tracks(
        frames, calibration, (info["width"], info["height"]), calibration_error
    )
    violations = find_violations(tracks, limit, heavy_limit, direction)

    result = Result(
        tracks=tracks,
        violations=violations,
        duration_s=frames[-1][0] - frames[0][0],
        frames_used=len(frames),
        annotated=out_dir / "annotated.mp4",
    )
    fps = _annotate(video, stride, info, frames, calibration, limit, heavy_limit, result)
    progress(0.95)
    for n, v in enumerate(violations):
        # The annotated video has a steady frame rate, so count frames, not source seconds.
        start = max(0.0, _frame_at(frames, v.time_s) / fps - 2)
        clip = out_dir / f"violation_{n + 1}.mp4"
        _ffmpeg(
            "-ss", f"{start:.2f}", "-i", str(result.annotated), "-t", "4",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(clip),
        )
        result.clips[n] = clip
    progress(1.0)
    return result


def _ffmpeg(*args: str) -> None:
    done = subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", *args], capture_output=True
    )
    if done.returncode:
        raise RuntimeError(f"ffmpeg failed: {done.stderr.decode(errors='replace')[-400:]}")


def _frame_at(frames, seconds: float) -> int:
    return int(np.argmin([abs(t - seconds) for t, _ in frames]))


def _annotate(video, stride, info, frames, calibration, limit, heavy_limit, result) -> float:
    """Write the annotated video and the stills. Returns the video's frame rate."""
    by_id = {t.id: t for t in result.tracks}
    flagged = defaultdict(list)
    for n, v in enumerate(result.violations):
        flagged[v.track_id].append((n, v))
    still_at = defaultdict(list)
    for n, v in enumerate(result.violations):
        still_at[_frame_at(frames, v.time_s)].append((n, v))

    # Draw on a picture of at most 1280 px, so labels stay readable. libx264 needs even sides.
    shrink = min(1.0, OUTPUT_WIDTH / info["width"])
    width, height = (int(info[k] * shrink) // 2 * 2 for k in ("width", "height"))
    fps = max(1.0, (len(frames) - 1) / max(result.duration_s, 0.1))
    writer = imageio_ffmpeg.write_frames(
        str(result.annotated), (width, height), pix_fmt_in="bgr24", fps=fps,
        codec="libx264", macro_block_size=1, quality=None,
        output_params=["-crf", "24", "-preset", "veryfast", "-movflags", "+faststart"],
    )
    writer.send(None)
    outline = (np.array(calibration.points) * shrink).astype(np.int32).reshape(-1, 1, 2)
    try:
        for n, (t, frame) in enumerate(read_frames(video, stride, info["fps"])):
            if n >= len(frames):
                break
            original = frame
            frame = cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)
            cv2.polylines(frame, [outline], True, YELLOW, 2, cv2.LINE_AA)
            boxes = {}
            for d in frames[n][1]:
                track = by_id.get(d.track_id)
                if not track:
                    continue
                boxes[d.track_id] = d.box
                _draw(frame, d, track, flagged.get(d.track_id), limit, heavy_limit, shrink)
            for number, v in still_at.get(n, []):
                path = result.annotated.parent / f"violation_{number + 1}.jpg"
                cv2.imwrite(str(path), _crop(original, boxes.get(v.track_id)))
                result.stills[number] = path
            writer.send(np.ascontiguousarray(frame))
    finally:
        writer.close()
    return fps


def _draw(frame, d, track, flags, limit, heavy_limit, shrink) -> None:
    x1, y1, x2, y2 = (int(v * shrink) for v in d.box)
    over = track.speed and is_over(track.speed, limit_for(track.label, limit, heavy_limit))
    colour = RED if flags or over else WHITE
    cv2.rectangle(frame, (x1, y1), (x2, y2), colour, 2)
    text = f"{track.label} {track.id}"
    if track.speed and track.label != "person":
        text = f"{track.speed.speed_kmh:.0f} km/h  {text}"
    others = [v.kind.replace("_", " ") for _, v in flags or [] if v.kind != OVERSPEED]
    text = "  ".join([text, *others])
    (w, h), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 1)
    top = max(0, y1 - h - 10)
    cv2.rectangle(frame, (x1, top), (x1 + w + 8, top + h + 10), colour, -1)
    cv2.putText(
        frame, text, (x1 + 4, top + h + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
        WHITE if colour == RED else DARK, 1, cv2.LINE_AA,
    )


def _crop(frame: np.ndarray, box) -> np.ndarray:
    """The full-detail picture around the vehicle, 16:9, with the vehicle outlined."""
    h, w = frame.shape[:2]
    if box is None:
        return frame
    x1, y1, x2, y2 = box
    frame = frame.copy()
    cv2.rectangle(
        frame, (int(x1), int(y1)), (int(x2), int(y2)), RED, max(2, round((x2 - x1) / 100))
    )
    cw = min(w, max(480, 2.5 * (x2 - x1), 2.5 * 16 / 9 * (y2 - y1)))
    ch = min(h, cw * 9 / 16)
    left = int(np.clip((x1 + x2) / 2 - cw / 2, 0, w - cw))
    top = int(np.clip((y1 + y2) / 2 - ch / 2, 0, h - ch))
    return frame[top : top + int(ch), left : left + int(cw)]
