import numpy as np
import pytest

from roadsentry.speed import fastest_measurable_kmh, measure


def drive(kmh, seconds=3.0, fps=15, noise=0.0, seed=0):
    """Times and road positions of a vehicle at a steady speed."""
    rng = np.random.default_rng(seed)
    t = np.arange(0, seconds, 1 / fps)
    m = np.column_stack([np.full_like(t, 5.0), 5 + kmh / 3.6 * t])
    return t, m + rng.normal(0, noise, (len(t), 2))


@pytest.mark.parametrize("kmh", [20, 40, 80, 120])
def test_speed_with_shaky_boxes(kmh):
    errors = [measure(*drive(kmh, noise=0.3, seed=s)).speed_kmh - kmh for s in range(30)]
    assert abs(np.mean(errors)) < 1.0
    assert np.max(np.abs(errors)) < 4.0


def test_uneven_frame_times_do_not_change_speed():
    t = np.cumsum(np.random.default_rng(1).uniform(0.03, 0.12, 50))
    m = np.column_stack([np.zeros_like(t), 70 / 3.6 * t])
    assert measure(t, m).speed_kmh == pytest.approx(70, abs=0.1)


def test_five_frames_a_second_is_enough():
    assert measure(*drive(72, fps=5)).speed_kmh == pytest.approx(72, abs=0.1)


@pytest.mark.parametrize("seconds", [1.2, 2, 3, 4])
@pytest.mark.parametrize("jump", [3, 8, 20])
def test_track_swapped_between_two_slow_cars(seconds, jump):
    t, m = drive(20, seconds=seconds)
    m[t > seconds / 2, 1] += jump
    got = measure(t, m)
    assert got is None or got.speed_kmh == pytest.approx(20, abs=1)


def test_short_tracks_give_no_speed():
    assert measure(*drive(60, seconds=0.3)) is None
    assert measure([], []) is None


def test_impossible_speed_is_dropped():
    assert measure(*drive(400)) is None


def test_error_includes_calibration_and_shake():
    steady = measure(*drive(60))
    # Long enough for a single window only, so there are no other readings to compare with.
    shaky = measure(*drive(60, seconds=0.66, fps=14, noise=0.3, seed=3))
    assert len(shaky.window_kmh) == 1
    assert steady.margin_kmh == pytest.approx(3.0, abs=0.01)  # 5% of 60
    assert shaky.margin_kmh > 0.05 * shaky.speed_kmh + 1


def test_direction_and_distance():
    t, m = drive(36, seconds=2)
    away, towards = measure(t, m), measure(t, m[::-1])
    assert away.along_m > 0 > towards.along_m
    assert away.moved_m == pytest.approx(towards.moved_m) == pytest.approx(19.3, abs=0.1)


def test_longer_area_can_time_faster_vehicles():
    assert fastest_measurable_kmh(20, 1 / 15) == pytest.approx(98, abs=1)
    assert fastest_measurable_kmh(30, 1 / 15) == pytest.approx(147, abs=1)
