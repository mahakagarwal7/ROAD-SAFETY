import subprocess

import cv2
import imageio_ffmpeg
import numpy as np
import pytest

from roadsentry import pipeline
from roadsentry.calibration import Calibration
from roadsentry.pipeline import Detection, VideoError, build_tracks, wheels_hidden

WIDE = Calibration([[100, 700], [1100, 700], [800, 200], [400, 200]], 10, 60)
QUAD = [[60, 230], [260, 230], [220, 40], [100, 40]]
SMALL = Calibration(QUAD, 8, 50)


def ffmpeg(*args):
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", *map(str, args)], check=True)


def make_video(path, *extra, seconds=4, rate=15):
    ffmpeg("-f", "lavfi", "-i", f"testsrc=s=320x240:r={rate}:d={seconds}", *extra,
           "-pix_fmt", "yuv420p", path)
    return path


def box_at(y, x=4.0):
    """A car box whose wheels are at this place on the road, in metres."""
    px, py = cv2.perspectiveTransform(np.array([[[x, y]]]), np.linalg.inv(SMALL.matrix))[0, 0]
    return (px - 10, py - 15, px + 10, py)


class OneCar:
    """Stands in for YOLO: a single car driving away at a steady speed."""

    def __init__(self, kmh, fps=15):
        self.step, self.n = kmh / 3.6 / fps, 0

    def __call__(self, frame):
        y = 2 + self.step * self.n
        self.n += 1
        return [Detection(1, "car", 0.9, box_at(y))] if y < 48 else []


# --- which positions are used -------------------------------------------------

def test_hidden_wheels():
    front, behind = (500, 400, 600, 500), (510, 350, 600, 450)
    assert wheels_hidden(behind, [front])
    assert not wheels_hidden(front, [behind])
    assert not wheels_hidden(behind, [(700, 400, 800, 500)])


def test_hidden_and_cut_off_vehicles_are_not_measured():
    frames = []
    for i in range(20):
        y = 600 - 10 * i
        frames.append((i / 10, [
            Detection(1, "car", 0.9, (500, y - 100, 600, y)),
            Detection(2, "car", 0.9, (510, y - 150, 600, y - 50)),  # behind car 1
            Detection(3, "car", 0.9, (0, y - 100, 600, y)),  # cut by the picture edge
            Detection(4, "person", 0.9, (900, y - 60, 920, y)),
        ]))
    tracks = {t.id: t for t in build_tracks(frames, WIDE, (1280, 720), 0.05)}
    assert set(tracks) == {1, 4}
    assert tracks[1].speed is not None


def test_vehicle_outside_the_marked_area_is_ignored():
    frames = [(i / 10, [Detection(1, "car", 0.9, (1150, 400 - 5 * i, 1250, 500 - 5 * i))])
              for i in range(20)]
    assert build_tracks(frames, WIDE, (1280, 720), 0.05) == []


def test_rider_is_not_a_person_on_foot():
    frames = [(i / 10, [
        Detection(1, "motorcycle", 0.9, (500, 500 - 5 * i, 540, 600 - 5 * i)),
        Detection(2, "person", 0.9, (505, 460 - 5 * i, 535, 570 - 5 * i)),
    ]) for i in range(20)]
    assert [t.label for t in build_tracks(frames, WIDE, (1280, 720), 0.05)] == ["motorcycle"]


def test_vehicle_type_is_the_most_confident_one():
    frames = [(i / 10, [Detection(1, "truck" if i == 3 else "car", 0.8,
                                  (500, 500 - 5 * i, 600, 600 - 5 * i))]) for i in range(15)]
    assert build_tracks(frames, WIDE, (1280, 720), 0.05)[0].label == "car"


# --- whole run ------------------------------------------------------------------

def test_video_in_speed_and_proof_out(tmp_path):
    video = make_video(tmp_path / "road.mp4", seconds=3)
    seen = []
    r = pipeline.process(video, tmp_path / "out", SMALL, limit=50, direction="towards",
                         detector=OneCar(70), progress=seen.append)
    assert r.tracks[0].speed.speed_kmh == pytest.approx(70, abs=1)
    assert sorted(v.kind for v in r.violations) == ["over_speed", "wrong_way"]
    assert len(r.clips) == len(r.stills) == 2
    assert all(p.stat().st_size > 0 for p in [*r.clips.values(), *r.stills.values(), r.annotated])
    assert pipeline.video_info(r.annotated)["frames"] == r.frames_used == 45
    assert seen == sorted(seen) and seen[-1] == 1


def test_every_second_frame_gives_the_same_speed(tmp_path):
    video = make_video(tmp_path / "road.mp4", seconds=3, rate=30)
    r = pipeline.process(video, tmp_path / "out", SMALL, limit=100, detector=OneCar(70))
    assert r.frames_used == 45
    assert r.tracks[0].speed.speed_kmh == pytest.approx(70, abs=1)
    assert r.violations == []


def test_clip_shows_the_vehicle_when_the_frame_rate_changes(tmp_path):
    """The picture is white only while the car is there, so the clip must be white too."""
    path = tmp_path / "phone.mp4"
    # 10 s at 30 fps, then 20 s at 5 fps. The car is there from 25 s to 27 s.
    ffmpeg("-f", "lavfi", "-i", "color=black:s=320x240:r=30:d=30", "-vf",
           "drawbox=c=white:t=fill:enable='between(t,25,27)',"
           "select='if(lt(t,10),1,not(mod(n,6)))'", "-fps_mode", "vfr", "-pix_fmt", "yuv420p", path)
    car = OneCar(72, fps=5)
    r = pipeline.process(path, tmp_path / "out", SMALL, limit=50,
                         detector=lambda f: car(f) if f.mean() > 128 else [])
    assert len(r.clips) == 1
    info = pipeline.video_info(r.clips[0])
    white = [f.mean() > 128 for _, f in pipeline.read_frames(r.clips[0], 1, info["fps"])]
    assert sum(white) >= 9  # nearly all of the 11 pictures that show the car


def test_frame_times_come_from_the_video_itself(tmp_path):
    path = tmp_path / "phone.mp4"
    # 4 s at 30 fps, then 4 s at 10 fps.
    ffmpeg("-f", "lavfi", "-i", "testsrc=s=320x240:r=30:d=8", "-vf",
           "select='if(lt(t,4),1,not(mod(n,3)))'", "-fps_mode", "vfr", "-pix_fmt", "yuv420p", path)
    times = [t for t, _ in pipeline.read_frames(path, 1, pipeline.video_info(path)["fps"])]
    assert times[60] == pytest.approx(2.0, abs=0.01)
    assert times[-1] - times[-2] == pytest.approx(0.1, abs=0.01)


# --- bad files --------------------------------------------------------------------

def test_file_that_is_not_a_video(tmp_path):
    fake = tmp_path / "fake.mp4"
    fake.write_bytes(b"not a video")
    with pytest.raises(VideoError, match="cannot be read"):
        pipeline.video_info(fake)


def test_very_low_frame_rate_is_refused(tmp_path):
    with pytest.raises(VideoError, match="frames a second"):
        pipeline.video_info(make_video(tmp_path / "slow.mp4", rate=4))


def test_half_copied_video_is_refused(tmp_path):
    whole = make_video(tmp_path / "whole.mp4", "-movflags", "+faststart", seconds=20)
    half = tmp_path / "half.mp4"
    half.write_bytes(whole.read_bytes()[: whole.stat().st_size // 2])
    with pytest.raises(VideoError, match="could be read"):
        pipeline.process(half, tmp_path / "out", SMALL, limit=50, detector=lambda f: [])


def test_video_without_a_stored_length(tmp_path):
    path = tmp_path / "live.webm"
    ffmpeg("-f", "lavfi", "-i", "testsrc=s=320x240:r=30:d=2", "-c:v", "libvpx", "-live", "1", path)
    info = pipeline.video_info(path)
    assert info["duration_s"] is None and info["frames"] == 0


def test_model_words_become_our_vehicle_names():
    assert pipeline.label_of("tuk tuk") == "auto-rickshaw"
    assert pipeline.label_of("electric rickshaw") == "auto-rickshaw"
    assert pipeline.label_of("passenger bus") == "bus"
    assert pipeline.label_of("car") == "car"


def test_the_bundled_model_knows_indian_vehicles():
    from pathlib import Path

    from roadsentry import config

    if not Path(config.MODEL).exists():
        pytest.skip("ROADSENTRY_MODEL points to a model that is not here")
    detector = pipeline.YoloDetector()
    names = {detector.names[i] for i in detector.classes}
    assert {"auto-rickshaw", "tractor", "bus", "truck", "car", "motorcycle", "person"} <= names
